"""Alert engine. One open alert per (zone, type, dataset); it is updated while the
condition holds and resolved automatically when the condition clears."""
import threading
import time
from collections import defaultdict, deque
from datetime import datetime

from analytics import history
from database.db import now_str
from models import repositories as repo


class AlertEngine:
    def __init__(self, db):
        self.db = db
        self.lock = threading.Lock()
        self.samples = defaultdict(deque)   # (dataset, zone_id) -> (time, count)
        self.red_since = {}

    def reset(self, dataset, zone_ids=None):
        """Forget rolling state and close open alerts (used when a source stops)."""
        with self.lock:
            for key in list(self.samples):
                if key[0] == dataset and (zone_ids is None or key[1] in zone_ids):
                    self.samples.pop(key, None)
                    self.red_since.pop(key, None)
            sql = "UPDATE alerts SET resolved_at = ? WHERE dataset = ? AND resolved_at IS NULL"
            args = [now_str(), dataset]
            if zone_ids is not None:
                if not zone_ids:
                    return
                sql += f" AND zone_id IN ({','.join('?' * len(zone_ids))})"
                args += list(zone_ids)
            self.db.execute(sql, args)

    def evaluate(self, zone_row, count, dataset, settings, average=None, now=None):
        now = time.time() if now is None else now
        key = (dataset, zone_row["id"])
        with self.lock:
            window = self.samples[key]
            window.append((now, count))
            while window and now - window[0][0] > settings["surge_window"]:
                window.popleft()

            percent = 100 * count / zone_row["capacity"]
            over = percent > settings["yellow_max"]
            self._set(zone_row, dataset, "capacity", over, count,
                      "critical" if percent >= 100 else "warning",
                      f"{zone_row['name']} is at {percent:.0f}% of capacity "
                      f"(threshold {settings['yellow_max']:.0f}%).")

            if over:
                duration = now - self.red_since.setdefault(key, now)
            else:
                self.red_since.pop(key, None)
                duration = 0
            self._set(zone_row, dataset, "sustained",
                      over and duration >= settings["sustained_seconds"], count, "critical",
                      f"{zone_row['name']} has stayed overcrowded for {int(duration // 60)} min "
                      f"{int(duration % 60)} s.")

            low = min(c for _, c in window)
            rise = count - low
            surge = (rise >= settings["surge_min_people"]
                     and rise >= max(low, 1) * settings["surge_percent"] / 100)
            self._set(zone_row, dataset, "surge", surge, count, "warning",
                      f"Rapid increase in {zone_row['name']}: +{rise} people within "
                      f"{settings['surge_window']:.0f} seconds.")

            if average is None:
                average = history.average_for_now(self.db, zone_row["id"], dataset, datetime.now())
            unusual = (average is not None
                       and count - average >= settings["above_avg_min_people"]
                       and count >= average * (1 + settings["above_avg_percent"] / 100))
            self._set(zone_row, dataset, "above_average", unusual, count, "info",
                      f"{zone_row['name']} has {count} people, well above the usual "
                      f"{average or 0:.0f} for this hour.")

    def _set(self, zone_row, dataset, kind, active, count, severity, description):
        existing = self.db.one(
            "SELECT id FROM alerts WHERE zone_id=? AND type=? AND dataset=? AND resolved_at IS NULL",
            (zone_row["id"], kind, dataset))
        stamp = now_str()
        if active and existing:
            self.db.execute(
                "UPDATE alerts SET updated_at=?, crowd_count=?, capacity=?, severity=?, description=? "
                "WHERE id=?",
                (stamp, count, zone_row["capacity"], severity, description, existing["id"]))
        elif active:
            self.db.execute(
                "INSERT INTO alerts (created_at, updated_at, location, zone, zone_id, type, severity, "
                "crowd_count, capacity, description, dataset) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (stamp, stamp, zone_row["location"], zone_row["name"], zone_row["id"], kind, severity,
                 count, zone_row["capacity"], description, dataset))
        elif existing:
            self.db.execute("UPDATE alerts SET resolved_at=? WHERE id=?", (stamp, existing["id"]))


def list_alerts(db, dataset, location_id=None, state="all", limit=100):
    sql = ("SELECT a.* FROM alerts a JOIN zones z ON z.id = a.zone_id WHERE a.dataset = ?")
    args = [dataset]
    if location_id:
        sql += " AND z.location_id = ?"
        args.append(location_id)
    if state == "active":
        sql += " AND a.resolved_at IS NULL"
    elif state == "resolved":
        sql += " AND a.resolved_at IS NOT NULL"
    sql += " ORDER BY (a.resolved_at IS NOT NULL), a.updated_at DESC, a.id DESC LIMIT ?"
    return db.query(sql, args + [limit])
