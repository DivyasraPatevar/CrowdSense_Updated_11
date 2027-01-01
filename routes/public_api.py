"""Read-only crowd information. Never exposes footage, sources or admin data."""
from datetime import datetime

from flask import Blueprint, jsonify

from analytics import history
from models import repositories as repo
from routes.helpers import ext, selected_location
from services.classification import LABELS, classify, describe

bp = Blueprint("public_api", __name__, url_prefix="/api/public")


@bp.get("/locations")
def locations():
    return jsonify(repo.locations(ext("db")))


@bp.get("/overview")
def overview():
    db, sim = ext("db"), ext("simulator")
    place = selected_location()
    settings = repo.settings(db)
    live = ext("detector").published(place["id"])
    zones, uncovered = [], []
    for row in repo.zones(db, place["id"]):
        if live is None:
            zones.append(describe(row, sim.current(row["id"]), settings))
        elif row["id"] in live["counts"]:
            zones.append(describe(row, live["counts"][row["id"]], settings))
        else:
            uncovered.append(row["name"])

    if live is None:
        source = {"mode": "simulated",
                  "message": "Demonstration mode: these figures are SIMULATED, not camera observations."}
    elif live["mode"] == "webcam":
        source = {"mode": "webcam", "message": "AI detection from a live camera. Counts are estimates."}
    else:
        source = {"mode": "video", "message": "AI analysis of a RECORDED video. This is not a live "
                                              "observation of the station."}

    total = sum(z["count"] for z in zones)
    capacity = sum(z["capacity"] for z in zones)
    status = classify(total, capacity, settings) if capacity else "green"
    suggestions = sorted((z for z in zones if z["status"] != "red"), key=lambda z: z["percent"])[:3]
    ext("recommendations").generate(place["id"], "demo" if live is None else ("video" if live["mode"] == "video" else "ai"), zones)
    recommendations = ext("recommendations").list(place["id"], "public",
                                                 "demo" if live is None else ("ai"))
    return jsonify(location=place, source=source, zones=zones, uncovered=uncovered, total=total,
                   capacity=capacity, status=status, label=LABELS[status],
                   high_zones=[z["zone"] for z in zones if z["status"] == "red"],
                   suggestions=suggestions,
                   recommendations=recommendations,
                   thresholds={k: settings[k] for k in ("green_max", "yellow_max")},
                   updated=datetime.now().strftime("%H:%M:%S"))


@bp.get("/history")
def public_history():
    """Trends from the demonstration dataset (clearly labelled on the page)."""
    db = ext("db")
    place = selected_location()
    settings = repo.settings(db)
    profile = history.hourly_profile(db, "demo", place["id"])
    capacity = sum(z["capacity"] for z in repo.zones(db, place["id"])) or 1
    hour = datetime.now().hour
    outlook = []
    for step in range(1, 5):
        h = (hour + step) % 24
        value = profile["expected"][h]
        if value is not None:
            status = classify(value, capacity, settings)
            outlook.append({"time": f"{h:02d}:00", "count": value, "status": status,
                            "label": LABELS[status]})
    return jsonify(profile=profile, peaks=history.peak_hours(profile), outlook=outlook,
                   trend=history.trend(db, "demo", place["id"]),
                   daily=history.daily(db, "demo", place["id"]),
                   note="Based on demonstration (sample and simulated) data.")
