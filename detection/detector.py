"""YOLO person detector with optional ByteTrack tracking."""
import importlib.util
from pathlib import Path

SETUP_HELP = ("Run:  pip install -r requirements.txt   then:  python download_model.py")


def availability(model_path):
    """(ok, message) without importing the heavy libraries."""
    missing = [pkg for pkg, module in (("opencv-python", "cv2"), ("ultralytics", "ultralytics"))
               if importlib.util.find_spec(module) is None]
    if missing:
        return False, f"AI detection is unavailable: {', '.join(missing)} not installed. {SETUP_HELP}"
    if not Path(model_path).is_file():
        return False, (f"AI detection is unavailable: model file not found at {model_path}. "
                       "Run:  python download_model.py")
    return True, "YOLO person detection is ready."


class PersonDetector:
    def __init__(self, model_path, confidence, image_size):
        from ultralytics import YOLO
        self.model = YOLO(str(model_path))
        self.confidence, self.image_size = confidence, image_size
        self.tracking = importlib.util.find_spec("lap") is not None

    def reset_tracker(self):
        predictor = getattr(self.model, "predictor", None)
        for tracker in getattr(predictor, "trackers", None) or []:
            tracker.reset()

    def detect(self, frame):
        """Return (boxes [[x1,y1,x2,y2]], track_ids or None). Class 0 = person."""
        options = dict(classes=[0], conf=self.confidence, imgsz=self.image_size, verbose=False)
        if self.tracking:
            result = self.model.track(frame, persist=True, tracker="bytetrack.yaml", **options)[0]
        else:
            result = self.model.predict(frame, **options)[0]
        boxes = result.boxes.xyxy.cpu().tolist()
        ids = result.boxes.id.int().cpu().tolist() if result.boxes.id is not None else None
        return boxes, ids
