import json

from database.db import now_str

DATASET_MODES = {"demo": ("sample", "simulated"), "ai": ("video", "webcam")}


def locations(db):
    return db.query("SELECT id, name FROM locations ORDER BY id")


def location(db, location_id):
    return db.one("SELECT id, name FROM locations WHERE id = ?", (location_id,))


def zones(db, location_id=None):
    sql = ("SELECT z.*, l.name AS location FROM zones z JOIN locations l ON l.id = z.location_id")
    if location_id is None:
        return db.query(sql + " ORDER BY z.location_id, z.id")
    return db.query(sql + " WHERE z.location_id = ? ORDER BY z.id", (location_id,))


def zone(db, zone_id):
    return db.one("SELECT z.*, l.name AS location FROM zones z "
                  "JOIN locations l ON l.id = z.location_id WHERE z.id = ?", (zone_id,))


def settings(db):
    return {r["key"]: r["value"] for r in db.query("SELECT key, value FROM settings")}


def save_settings(db, values):
    db.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", list(values.items()))


def insert_readings(db, rows):
    db.executemany(
        "INSERT INTO readings (timestamp, location, zone, zone_id, crowd_count, capacity, status, mode) "
        "VALUES (:timestamp, :location, :zone, :zone_id, :crowd_count, :capacity, :status, :mode)", rows)


def reading(zone_row, count, status, mode, when=None):
    return {"timestamp": now_str(when), "location": zone_row["location"], "zone": zone_row["name"],
            "zone_id": zone_row["id"], "crowd_count": int(count), "capacity": zone_row["capacity"],
            "status": status, "mode": mode}


def sources(db):
    rows = db.query("SELECT s.*, l.name AS location FROM sources s "
                    "JOIN locations l ON l.id = s.location_id ORDER BY s.id DESC")
    for row in rows:
        row["regions"] = json.loads(row["regions"])
    return rows


def source(db, source_id):
    return next((s for s in sources(db) if s["id"] == source_id), None)
