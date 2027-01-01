"""Authenticated JSON API used by the Authority Dashboard."""
import csv
import io
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Blueprint, Response, abort, current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from analytics import history
from database.db import now_str
from detection.detector import availability
from detection.pipeline import delete_footage, grab_snapshot
from detection.zones import clean_regions
from models import repositories as repo
from routes.helpers import (ext, json_body, number, selected_dataset, selected_location, text)
from services import security
from services.alerts import list_alerts
from services.classification import LABELS, classify, describe

bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


@bp.before_request
@security.login_required
def require_login():
    """Protects every route in this blueprint."""


@bp.get("/locations")
def locations():
    return jsonify(repo.locations(ext("db")))


@bp.get("/overview")
def overview():
    db, sim, detector = ext("db"), ext("simulator"), ext("detector")
    place, dataset = selected_location(), selected_dataset()
    settings = repo.settings(db)
    status_info = detector.status()
    ai_here = status_info.get("location_id") == place["id"]
    zones, updated, live = [], None, False
    for row in repo.zones(db, place["id"]):
        count = None
        if dataset == "demo":
            count, live = sim.current(row["id"]), True
            updated = now_str(sim.updated_at) if sim.updated_at else None
        elif status_info.get("state") == "running" and ai_here and status_info.get("counts") is not None:
            count, live = status_info["counts"].get(row["id"]), True
            updated = now_str()
        else:
            last = db.one("SELECT crowd_count, timestamp FROM readings WHERE zone_id=? AND mode IN "
                          "('video','webcam') ORDER BY timestamp DESC, id DESC LIMIT 1", (row["id"],))
            if last:
                count, updated = last["crowd_count"], last["timestamp"]
        if count is None:
            continue
        item = describe(row, count, settings)
        average = history.average_for_now(db, row["id"], dataset, datetime.now())
        item["average"] = None if average is None else round(average)
        zones.append(item)
    total, capacity = sum(z["count"] for z in zones), sum(z["capacity"] for z in zones)
    status = classify(total, capacity, settings) if capacity else "green"
    profile = history.hourly_profile(db, dataset, place["id"])
    averages = [z["average"] for z in zones if z["average"] is not None]
    ext("recommendations").generate(place["id"], dataset, zones)
    recommendations = ext("recommendations").list(place["id"], "admin", dataset)
    return jsonify(location=place, dataset=dataset, live=live, updated=updated, zones=zones,
                   total=total, capacity=capacity, status=status, label=LABELS[status],
                   average=sum(averages) if averages else None,
                   peaks=history.peak_hours(profile),
                   trend=history.trend(db, dataset, place["id"]),
                   alerts=list_alerts(db, dataset, place["id"], "active", 20),
                   recommendations=recommendations,
                   detection=status_info)


@bp.get("/recommendations")
def recommendations():
    place, dataset = selected_location(), selected_dataset()
    return jsonify(ext("recommendations").list(place["id"], "admin", dataset))


@bp.put("/recommendations/<int:recommendation_id>/status")
def recommendation_status(recommendation_id):
    data = json_body()
    status = str(data.get("status", "")).strip()
    if status not in ("Pending", "In Progress", "Completed"):
        abort(400, "Status must be Pending, In Progress or Completed.")
    row = ext("db").one("SELECT id FROM recommendations WHERE id=? AND audience='admin'",
                        (recommendation_id,))
    if not row:
        abort(404, "Unknown recommendation.")
    stamp = now_str()
    ext("db").execute("UPDATE recommendations SET status=?, updated_at=? WHERE id=?",
                      (status, stamp, recommendation_id))
    return jsonify(ok=True)


@bp.get("/analytics")
def analytics():
    db = ext("db")
    place, dataset = selected_location(), selected_dataset()
    raw = request.args.get("zone", "")
    zone_id = None
    if raw:
        if raw not in {str(z["id"]) for z in repo.zones(db, place["id"])}:
            abort(404, "Unknown zone.")
        zone_id = int(raw)
    settings = repo.settings(db)
    profile = history.hourly_profile(db, dataset, place["id"], zone_id)
    return jsonify(zones=repo.zones(db, place["id"]), profile=profile,
                   peaks=history.peak_hours(profile),
                   trend=history.trend(db, dataset, place["id"], zone_id),
                   daily=history.daily(db, dataset, place["id"]),
                   weekly=history.weekly(db, dataset, place["id"]),
                   unusual=history.unusual_increases(db, dataset, place["id"],
                                                     settings["above_avg_percent"],
                                                     settings["above_avg_min_people"]))


@bp.get("/export.csv")
def export():
    place, dataset = selected_location(), selected_dataset()
    since = (date.today() - timedelta(days=7)).isoformat()
    rows = ext("db").query(
        "SELECT r.timestamp, r.location, r.zone, r.crowd_count, r.capacity, r.status, r.mode "
        "FROM readings r JOIN zones z ON z.id = r.zone_id WHERE z.location_id=? AND r.mode IN (?,?) "
        "AND r.timestamp >= ? ORDER BY r.timestamp", (place["id"], *repo.DATASET_MODES[dataset], since))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["timestamp", "location", "zone", "crowd_count", "capacity", "status", "mode"])
    for row in rows:    # neutralise spreadsheet formula injection in zone names
        writer.writerow([f"'{v}" if str(v)[:1] in ("=", "+", "-", "@") else v for v in row.values()])
    return Response(out.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename=crowdsense-{dataset}.csv"})


# ---------------------------------------------------------------- alerts
@bp.get("/alerts")
def alerts():
    state = request.args.get("state", "all")
    if state not in ("all", "active", "resolved"):
        abort(400, "Unknown alert state.")
    return jsonify(list_alerts(ext("db"), selected_dataset(), selected_location()["id"], state, 200))


@bp.post("/alerts/<int:alert_id>/acknowledge")
def acknowledge(alert_id):
    ext("db").execute("UPDATE alerts SET acknowledged = 1 WHERE id = ?", (alert_id,))
    return jsonify(ok=True)


@bp.post("/demo/surge")
def demo_surge():
    zone_row = repo.zone(ext("db"), number(json_body(), "zone_id", 1, 10**9, integer=True))
    if not zone_row:
        abort(404, "Unknown zone.")
    ext("simulator").trigger_surge(zone_row["id"])
    return jsonify(ok=True, message=f"Simulating a 3-minute surge in {zone_row['name']}.")


# ---------------------------------------------------------------- zones & settings
@bp.get("/zones")
def zones():
    return jsonify(repo.zones(ext("db"), selected_location()["id"]))


@bp.post("/zones")
def add_zone():
    data, db = json_body(), ext("db")
    location_id = number(data, "location_id", 1, 10**9, integer=True)
    if not repo.location(db, location_id):
        abort(404, "Unknown location.")
    try:
        zone_id = db.execute("INSERT INTO zones (location_id, name, capacity) VALUES (?,?,?)",
                             (location_id, text(data, "name", 40),
                              number(data, "capacity", 1, 100000, integer=True)))
    except sqlite3.IntegrityError:
        abort(409, "A zone with that name already exists here.")
    return jsonify(ok=True, id=zone_id), 201


@bp.put("/zones/<int:zone_id>")
def update_zone(zone_id):
    data, db = json_body(), ext("db")
    if not repo.zone(db, zone_id):
        abort(404, "Unknown zone.")
    try:
        db.execute("UPDATE zones SET name=?, capacity=? WHERE id=?",
                   (text(data, "name", 40), number(data, "capacity", 1, 100000, integer=True), zone_id))
    except sqlite3.IntegrityError:
        abort(409, "A zone with that name already exists here.")
    db.execute("UPDATE readings SET zone = (SELECT name FROM zones WHERE id=?) WHERE zone_id=?",
               (zone_id, zone_id))
    return jsonify(ok=True)


@bp.delete("/zones/<int:zone_id>")
def delete_zone(zone_id):
    db = ext("db")
    zone_row = repo.zone(db, zone_id)
    if not zone_row:
        abort(404, "Unknown zone.")
    if ext("detector").running():
        abort(409, "Stop AI detection before deleting zones.")
    if len(repo.zones(db, zone_row["location_id"])) == 1:
        abort(409, "A location needs at least one zone.")
    db.execute("DELETE FROM zones WHERE id=?", (zone_id,))
    for source in repo.sources(db):
        if source["regions"].pop(str(zone_id), None) is not None:
            _save_regions(source["id"], source["regions"])
    return jsonify(ok=True)


@bp.get("/settings")
def get_settings():
    return jsonify(repo.settings(ext("db")))


@bp.post("/settings")
def save_settings():
    data = json_body()
    values = {
        "green_max": number(data, "green_max", 1, 99),
        "yellow_max": number(data, "yellow_max", 2, 100),
        "surge_percent": number(data, "surge_percent", 5, 500),
        "surge_min_people": number(data, "surge_min_people", 1, 10000),
        "surge_window": number(data, "surge_window", 10, 600),
        "sustained_seconds": number(data, "sustained_seconds", 10, 3600),
        "above_avg_percent": number(data, "above_avg_percent", 5, 500),
        "above_avg_min_people": number(data, "above_avg_min_people", 1, 10000),
    }
    if values["green_max"] >= values["yellow_max"]:
        abort(400, "The Green limit must be lower than the Yellow limit.")
    repo.save_settings(ext("db"), values)
    return jsonify(ok=True)


@bp.post("/password")
def change_password():
    data, db = json_body(), ext("db")
    user = security.current_user()
    new = str(data.get("new_password", ""))
    if not check_password_hash(user["password_hash"], str(data.get("current_password", ""))):
        abort(400, "Current password is incorrect.")
    problem = security.validate_credentials(user["username"], new)
    if problem:
        abort(400, problem)
    db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), user["id"]))
    session["fp"] = security.session_fingerprint(db.one("SELECT * FROM users WHERE id=?", (user["id"],)))
    return jsonify(ok=True)


# ---------------------------------------------------------------- camera / video sources
def _source_or_404(source_id):
    source = repo.source(ext("db"), source_id)
    if not source:
        abort(404, "Unknown source.")
    return source


def _save_regions(source_id, regions):
    import json
    ext("db").execute("UPDATE sources SET regions=? WHERE id=?", (json.dumps(regions), source_id))


def _location_from(value):
    found = repo.location(ext("db"), int(value)) if str(value).isdigit() else None
    if not found:
        abort(400, "Choose a location.")
    return found["id"]


@bp.get("/sources")
def sources():
    ok, message = availability(current_app.config["MODEL_PATH"])
    items = repo.sources(ext("db"))
    for item in items:
        path = item.pop("path")
        item["available"] = item["type"] == "webcam" or bool(path and Path(path).is_file())
    return jsonify(sources=items, ai={"available": ok, "message": message},
                   detection=ext("detector").status())


@bp.post("/sources/upload")
def upload():
    file = request.files.get("video")
    if not file or not file.filename:
        abort(400, "Choose a video file.")
    extension = Path(file.filename).suffix.lower()
    if extension not in current_app.config["ALLOWED_VIDEO_EXTENSIONS"]:
        abort(400, "Allowed formats: " + ", ".join(sorted(current_app.config["ALLOWED_VIDEO_EXTENSIONS"])))
    if request.form.get("authorised") != "yes":
        abort(400, "Confirm that you are authorised to use this footage.")
    location_id = _location_from(request.form.get("location_id"))
    try:
        import cv2
    except ImportError:
        abort(503, "OpenCV is not installed. Run: pip install -r requirements.txt")
    folder = Path(current_app.config["UPLOAD_DIR"])
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{secrets.token_hex(16)}{extension}"    # never trust the client's name
    file.save(path)
    capture = cv2.VideoCapture(str(path))
    readable = capture.isOpened() and capture.read()[0]
    capture.release()
    if not readable:
        path.unlink(missing_ok=True)
        abort(400, "That file is not a readable video.")
    name = (request.form.get("name", "").strip() or Path(file.filename).stem)[:60]
    source_id = ext("db").execute(
        "INSERT INTO sources (name, type, location_id, path, created_at) VALUES (?,?,?,?,?)",
        (name, "video", location_id, str(path), now_str()))
    return jsonify(ok=True, id=source_id), 201


@bp.post("/sources/webcam")
def add_webcam():
    data = json_body()
    source_id = ext("db").execute(
        "INSERT INTO sources (name, type, location_id, device_index, created_at) VALUES (?,?,?,?,?)",
        (text(data, "name"), "webcam", _location_from(data.get("location_id")),
         number(data, "device_index", 0, 9, integer=True), now_str()))
    return jsonify(ok=True, id=source_id), 201


@bp.get("/sources/<int:source_id>/snapshot")
def snapshot(source_id):
    source = _source_or_404(source_id)
    detector = ext("detector")
    if detector.running() and detector.status().get("source_id") == source_id:
        abort(409, "Stop detection to edit this source's regions.")
    try:
        image = grab_snapshot(source) if (source["type"] == "webcam" or source["path"]) else None
    except ImportError:
        abort(503, "OpenCV is not installed.")
    if image is None:
        abort(422, "Could not read a frame. Check the camera or upload the video again.")
    return Response(image, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


@bp.post("/sources/<int:source_id>/regions")
def regions(source_id):
    source = _source_or_404(source_id)
    valid = {z["id"] for z in repo.zones(ext("db"), source["location_id"])}
    try:
        cleaned = clean_regions(json_body().get("regions"), valid)
    except ValueError as exc:
        abort(400, str(exc))
    _save_regions(source_id, cleaned)
    return jsonify(ok=True)


@bp.post("/sources/<int:source_id>/start")
def start(source_id):
    data = json_body()
    try:
        ext("detector").start(_source_or_404(source_id), loop=bool(data.get("loop", True)),
                              publish=bool(data.get("publish", False)))
    except RuntimeError as exc:
        abort(409, str(exc))
    return jsonify(ok=True)


@bp.post("/detection/stop")
def stop():
    ext("detector").stop()
    return jsonify(ok=True)


@bp.delete("/sources/<int:source_id>")
def delete_source(source_id):
    source = _source_or_404(source_id)
    detector = ext("detector")
    if detector.running() and detector.status().get("source_id") == source_id:
        detector.stop()
    delete_footage(ext("db"), source)
    ext("db").execute("DELETE FROM sources WHERE id=?", (source_id,))
    return jsonify(ok=True)


@bp.get("/detection/stream")
def stream():
    detector = ext("detector")
    if not detector.running():
        abort(404, "Detection is not running.")
    return Response(detector.frames(), mimetype="multipart/x-mixed-replace; boundary=frame",
                    headers={"Cache-Control": "no-store"})
