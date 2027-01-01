"""Demonstration mode: synthetic railway-station crowd data.

Everything produced here is stored with mode 'sample' (back-filled history) or
'simulated' (live ticks) and is never mixed with AI observations."""
import logging
import math
import random
import threading
import time
from datetime import datetime, timedelta

from models import repositories as repo
from services.classification import classify

log = logging.getLogger(__name__)


def profile(when):
    """Fraction of capacity typically occupied at this moment (two rush hours)."""
    h = when.hour + when.minute / 60
    peak = lambda centre, width, height: height * math.exp(-((h - centre) / width) ** 2)
    value = 0.12 + peak(9, 1.6, 0.55) + peak(13, 2.5, 0.22) + peak(18.3, 1.9, 0.62)
    if h < 4.5:
        value *= 0.45
    if when.weekday() >= 5:
        value *= 0.82
    elif when.weekday() == 4 and h >= 15:
        value *= 1.12
    return value


def expected_count(zone_row, when):
    return zone_row["capacity"] * zone_row["popularity"] * profile(when)


def seed_history(db, days):
    """Create half-hourly sample history, or top it up to the present."""
    rng = random.Random(42)
    settings = repo.settings(db)
    now = datetime.now().replace(second=0, microsecond=0)
    now = now.replace(minute=30 if now.minute >= 30 else 0)
    start = now - timedelta(days=days)
    for zone_row in repo.zones(db):
        last = db.one("SELECT MAX(timestamp) AS t FROM readings WHERE zone_id=? AND mode IN "
                      "('sample','simulated')", (zone_row["id"],))["t"]
        when = start
        if last:
            previous = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
            previous = previous.replace(minute=30 if previous.minute >= 30 else 0, second=0)
            when = max(start, previous + timedelta(minutes=30))
        rows = []
        while when <= now:
            value = expected_count(zone_row, when) * rng.gauss(1, 0.09)
            if rng.random() < 0.004:        # occasional unusual surge
                value *= rng.uniform(1.6, 2.0)
            count = max(0, round(min(value, zone_row["capacity"] * 1.15)))
            status = classify(count, zone_row["capacity"], settings)
            rows.append(repo.reading(zone_row, count, status, "sample", when))
            when += timedelta(minutes=30)
        if rows:
            repo.insert_readings(db, rows)


class Simulator:
    def __init__(self, db, alert_engine, tick, save_interval, retention_days):
        self.db, self.alerts = db, alert_engine
        self.tick_seconds, self.save_interval = tick, save_interval
        self.retention_days = retention_days
        self.counts = {}            # zone_id -> current simulated count
        self.surges = {}            # zone_id -> end time of a forced surge
        self.updated_at = None
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._last_save = 0

    def trigger_surge(self, zone_id, seconds=180):
        with self.lock:
            self.surges[zone_id] = time.time() + seconds

    def tick(self, save=None):
        settings = repo.settings(self.db)
        now = time.time()
        save = now - self._last_save >= self.save_interval if save is None else save
        rows = []
        for zone_row in repo.zones(self.db):
            zid, capacity = zone_row["id"], zone_row["capacity"]
            target = expected_count(zone_row, datetime.now())
            with self.lock:
                surging = self.surges.get(zid, 0) > now
                current = self.counts.get(zid, target * random.uniform(0.85, 1.15))
                if surging:
                    current += (capacity * 1.02 - current) * 0.35
                else:
                    current += (target - current) * 0.12 + random.gauss(0, capacity * 0.007)
                current = max(0.0, min(current, capacity * 1.15))
                self.counts[zid] = current
            count = round(current)
            self.alerts.evaluate(zone_row, count, "demo", settings)
            if save:
                rows.append(repo.reading(zone_row, count, classify(count, capacity, settings),
                                         "simulated"))
        if rows:
            repo.insert_readings(self.db, rows)
            self._last_save = now
        self.updated_at = datetime.now()

    def current(self, zone_id):
        with self.lock:
            return round(self.counts.get(zone_id, 0))

    def prune(self):
        cutoff = (datetime.now() - timedelta(days=self.retention_days)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.execute("DELETE FROM readings WHERE timestamp < ?", (cutoff,))
        self.db.execute("DELETE FROM alerts WHERE resolved_at IS NOT NULL AND resolved_at < ?", (cutoff,))

    def start(self):
        def loop():
            while not self._stop.wait(self.tick_seconds):
                try:
                    self.tick()
                except Exception:       # keep the demo alive; details go to the console
                    log.exception("Simulator tick failed")

        self.prune()
        self.tick()
        threading.Thread(target=loop, daemon=True, name="simulator").start()

    def stop(self):
        self._stop.set()
