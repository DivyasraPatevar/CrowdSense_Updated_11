"""Runs one video/webcam analysis at a time in a background thread.

Frames are processed in memory only. Nothing but counts and alerts is written."""
import logging
import statistics
import sys
import threading
import time
from collections import deque
from pathlib import Path

from detection.detector import PersonDetector, availability
from detection.zones import count_by_zone
from models import repositories as repo
from services.classification import classify

log = logging.getLogger(__name__)
COLOURS = {"green": (94, 197, 34), "yellow": (11, 179, 245), "red": (68, 68, 239)}  # BGR


def open_capture(source):
    import cv2
    if source["type"] == "webcam":
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        return cv2.VideoCapture(int(source["device_index"]), backend)
    return cv2.VideoCapture(source["path"])


def grab_snapshot(source):
    """One JPEG frame, held in memory, for drawing zone regions."""
    import cv2
    capture = open_capture(source)
    try:
        ok, frame = capture.read()
        if ok and source["type"] == "webcam":       # let exposure settle
            for _ in range(5):
                ok, frame = capture.read()
        if not ok:
            return None
        return cv2.imencode(".jpg", resize(frame))[1].tobytes()
    finally:
        capture.release()


def resize(frame, max_width=1280):
    import cv2
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame
    return cv2.resize(frame, (max_width, int(height * max_width / width)))


def delete_footage(db, source):
    if source.get("path"):
        Path(source["path"]).unlink(missing_ok=True)
        db.execute("UPDATE sources SET path = NULL WHERE id = ?", (source["id"],))


class DetectionManager:
    def __init__(self, db, alert_engine, config):
        self.db, self.alerts, self.config = db, alert_engine, config
        self.control = threading.Lock()     # serialises start/stop
        self.lock = threading.Lock()        # protects state and frame
        self.frame_ready = threading.Condition(self.lock)
        self.thread = None
        self.stop_event = threading.Event()
        self.jpeg = None
        self.frame_number = 0
        self.state = {"state": "idle"}

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def status(self):
        with self.lock:
            return dict(self.state)

    def published(self, location_id):
        """Live AI result for the public dashboard, only if the admin published it."""
        s = self.status()
        if (s.get("state") == "running" and s.get("publish") and s.get("location_id") == location_id
                and s.get("counts") is not None):
            return s
        return None

    def start(self, source, loop=True, publish=False):
        ok, message = availability(self.config["MODEL_PATH"])
        if not ok:
            raise RuntimeError(message)
        if not source["regions"]:
            raise RuntimeError("Set up the zone regions for this source first.")
        if source["type"] == "video" and not (source["path"] and Path(source["path"]).is_file()):
            raise RuntimeError("This video has been deleted. Upload it again.")
        with self.control:
            if self.running():
                raise RuntimeError("Another analysis is running. Stop it first.")
            self.stop_event.clear()
            with self.lock:
                self.jpeg = None
                self.state = {"state": "starting", "source_id": source["id"], "source": source["name"],
                              "mode": source["type"], "location_id": source["location_id"],
                              "location": source["location"], "loop": loop, "publish": publish,
                              "counts": None}
            self.thread = threading.Thread(target=self._run, args=(source, loop), daemon=True)
            self.thread.start()

    def stop(self):
        with self.control:
            if self.thread:
                self.stop_event.set()
                self.thread.join(timeout=30)

    def _update(self, **values):
        with self.lock:
            self.state.update(values)

    def _run(self, source, loop):
        capture = None
        zone_ids = [int(z) for z in source["regions"]]
        final, error = "stopped", None
        try:
            import cv2
            detector = PersonDetector(self.config["MODEL_PATH"], self.config["DETECTION_CONFIDENCE"],
                                      self.config["DETECTION_IMAGE_SIZE"])
            capture = open_capture(source)
            if not capture.isOpened():
                raise RuntimeError("Could not open the camera." if source["type"] == "webcam"
                                   else "Could not open the video file.")
            is_file = source["type"] == "video"
            fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
            if not 1 <= fps <= 120:
                fps = 25.0
            history = deque(maxlen=5)
            started = time.time()
            position, processed, last_save, last_alert = 0, 0, 0.0, 0.0

            while not self.stop_event.is_set():
                if is_file:     # skip frames so analysis keeps pace with the video clock
                    due = int((time.time() - started) * fps)
                    while position < due and capture.grab():
                        position += 1
                ok, frame = capture.read()
                position += 1
                if not ok:
                    if is_file and loop and processed:
                        capture.release()
                        capture = open_capture(source)
                        if not capture.isOpened():
                            raise RuntimeError("Could not reopen the video file.")
                        detector.reset_tracker()
                        history.clear()
                        started, position = time.time(), 0
                        continue
                    if is_file and processed:
                        final = "finished"
                        break
                    raise RuntimeError("No frames could be read from the source.")

                tick = time.time()
                frame = resize(frame)
                boxes, ids = detector.detect(frame)
                height, width = frame.shape[:2]
                raw, outside = count_by_zone(boxes, width, height, source["regions"])
                history.append(raw)
                # median of recent frames removes one-frame flicker
                counts = {z: round(statistics.median(h.get(z, 0) for h in history)) for z in raw}
                processed += 1

                zone_rows = [z for z in repo.zones(self.db, source["location_id"]) if z["id"] in counts]
                settings = repo.settings(self.db)
                self._annotate(frame, boxes, ids, source["regions"], zone_rows, counts, settings)
                encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
                now = time.time()
                with self.lock:
                    self.jpeg = encoded
                    self.frame_number += 1
                    self.state.update(state="running", counts=counts, detected=len(boxes),
                                      outside=outside, processed=processed, tracking=ids is not None,
                                      fps=round(1 / max(now - tick, 1e-3), 1), updated=now)
                    self.frame_ready.notify_all()

                if now - last_alert >= 2:
                    for row in zone_rows:
                        self.alerts.evaluate(row, counts[row["id"]], "ai", settings)
                    last_alert = now
                if now - last_save >= self.config["AI_SAVE_INTERVAL"]:
                    repo.insert_readings(self.db, [
                        repo.reading(r, counts[r["id"]],
                                     classify(counts[r["id"]], r["capacity"], settings), source["type"])
                        for r in zone_rows])
                    last_save = now
                if is_file:     # don't run faster than the video itself
                    time.sleep(max(0, position / fps - (time.time() - started)))
        except Exception as exc:
            log.exception("Detection failed")
            final, error = "error", str(exc)
        finally:
            if capture is not None:
                capture.release()
            self.alerts.reset("ai", zone_ids)
            if final == "finished":
                delete_footage(self.db, source)
            with self.lock:
                self.state.update(state=final, error=error)
                self.jpeg = None
                self.frame_ready.notify_all()

    @staticmethod
    def _annotate(frame, boxes, ids, regions, zone_rows, counts, settings):
        import cv2
        height, width = frame.shape[:2]
        for row in zone_rows:
            x1, y1, x2, y2 = regions[str(row["id"])]
            colour = COLOURS[classify(counts[row["id"]], row["capacity"], settings)]
            a, b = (int(x1 * width), int(y1 * height)), (int(x2 * width) - 1, int(y2 * height) - 1)
            cv2.rectangle(frame, a, b, colour, 2)
            label = f"{row['name']}: {counts[row['id']]}/{row['capacity']}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            cv2.rectangle(frame, a, (a[0] + tw + 10, a[1] + th + 12), (40, 24, 10), -1)
            cv2.putText(frame, label, (a[0] + 5, a[1] + th + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        colour, 1, cv2.LINE_AA)
        for index, box in enumerate(boxes):
            x1, y1, x2, y2 = map(int, box)
            cv2.rectangle(frame, (x1, y1), (x2, y2), (238, 211, 34), 2)
            if ids:
                cv2.putText(frame, f"#{ids[index]}", (x1, max(12, y1 - 4)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (238, 211, 34), 1, cv2.LINE_AA)

    def frames(self):
        """MJPEG generator for the authenticated authority view."""
        seen = -1
        while True:
            with self.frame_ready:
                self.frame_ready.wait_for(
                    lambda: self.frame_number != seen or not self.running(), timeout=2)
                if not self.running():
                    return
                if self.jpeg is None or self.frame_number == seen:
                    continue
                seen, data = self.frame_number, self.jpeg
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n"
