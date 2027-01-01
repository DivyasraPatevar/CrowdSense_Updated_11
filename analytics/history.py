"""Aggregations. Readings are first averaged per (day, hour, zone) so that dense
live data and half-hourly sample data carry equal weight, then zones are summed.

`dataset` is 'demo' (sample + simulated) or 'ai' (video + webcam); never both."""
from collections import defaultdict
from datetime import date, datetime, timedelta

from models.repositories import DATASET_MODES

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _zone_hours(db, dataset, days, location_id=None, zone_id=None):
    """Rows of (day, hour, zone_id, zone, avg)."""
    modes = DATASET_MODES[dataset]
    since = (date.today() - timedelta(days=days)).isoformat() + " 00:00:00"
    sql = ("SELECT substr(r.timestamp,1,10) AS day, CAST(substr(r.timestamp,12,2) AS INTEGER) AS hour, "
           "r.zone_id, z.name AS zone, AVG(r.crowd_count) AS avg FROM readings r "
           "JOIN zones z ON z.id = r.zone_id WHERE r.mode IN (?,?) AND r.timestamp >= ?")
    args = [*modes, since]
    if location_id:
        sql += " AND z.location_id = ?"
        args.append(location_id)
    if zone_id:
        sql += " AND r.zone_id = ?"
        args.append(zone_id)
    return db.query(sql + " GROUP BY day, hour, r.zone_id ORDER BY day, hour", args)


def _totals(rows):
    totals = defaultdict(float)
    for row in rows:
        totals[(row["day"], row["hour"])] += row["avg"]
    return totals


def _mean(values):
    return sum(values) / len(values) if values else None


def average_for_now(db, zone_id, dataset, when):
    """Historical average for this zone at this hour, excluding today (None if unknown)."""
    since = (when - timedelta(days=28)).strftime("%Y-%m-%d 00:00:00")
    row = db.one(
        "SELECT AVG(a) AS avg, COUNT(*) AS n FROM (SELECT AVG(crowd_count) AS a FROM readings "
        "WHERE zone_id=? AND mode IN (?,?) AND timestamp >= ? AND timestamp < ? "
        "AND substr(timestamp,12,2)=? GROUP BY substr(timestamp,1,10))",
        (zone_id, *DATASET_MODES[dataset], since, when.strftime("%Y-%m-%d 00:00:00"),
         when.strftime("%H")))
    return row["avg"] if row["n"] >= 2 else None


def trend(db, dataset, location_id, zone_id=None, hours=24):
    totals = _totals(_zone_hours(db, dataset, 2, location_id, zone_id))
    end = datetime.now().replace(minute=0, second=0, microsecond=0)
    labels, values = [], []
    for offset in range(hours - 1, -1, -1):
        slot = end - timedelta(hours=offset)
        key = (slot.date().isoformat(), slot.hour)
        labels.append(slot.strftime("%H:00"))
        values.append(round(totals[key]) if key in totals else None)
    return {"labels": labels, "values": values}


def hourly_profile(db, dataset, location_id, zone_id=None):
    """Average and expected crowd by hour of day. 'Expected' uses the same weekday
    when at least two such days exist, otherwise all previous days."""
    today = date.today()
    everyday, weekday, todays = defaultdict(list), defaultdict(list), {}
    for (day, hour), value in _totals(_zone_hours(db, dataset, 28, location_id, zone_id)).items():
        if day == today.isoformat():
            todays[hour] = value
            continue
        everyday[hour].append(value)
        if date.fromisoformat(day).weekday() == today.weekday():
            weekday[hour].append(value)
    average = [_mean(everyday[h]) for h in range(24)]
    expected = [_mean(weekday[h]) if len(weekday[h]) >= 2 else average[h] for h in range(24)]
    rounded = lambda items: [None if v is None else round(v) for v in items]
    return {"labels": [f"{h:02d}:00" for h in range(24)], "average": rounded(average),
            "expected": rounded(expected),
            "today": rounded([todays.get(h) for h in range(24)]),
            "weekday": DAY_NAMES[today.weekday()]}


def peak_hours(profile_data, top=3):
    ranked = sorted(((v, h) for h, v in enumerate(profile_data["average"]) if v), reverse=True)
    return [{"hour": h, "label": f"{h:02d}:00-{(h + 1) % 24:02d}:00", "average": v}
            for v, h in ranked[:top]]


def daily(db, dataset, location_id, days=7):
    by_day = defaultdict(list)
    for (day, _), value in _totals(_zone_hours(db, dataset, days - 1, location_id)).items():
        by_day[day].append(value)
    labels, average, peak = [], [], []
    for offset in range(days - 1, -1, -1):
        d = date.today() - timedelta(days=offset)
        values = by_day.get(d.isoformat())
        labels.append(d.strftime("%a %d %b"))
        average.append(round(_mean(values)) if values else None)
        peak.append(round(max(values)) if values else None)
    return {"labels": labels, "average": average, "peak": peak}


def weekly(db, dataset, location_id):
    """This calendar week against last week, by weekday (average crowd)."""
    by_day = defaultdict(list)
    for (day, _), value in _totals(_zone_hours(db, dataset, 14, location_id)).items():
        by_day[day].append(value)
    monday = date.today() - timedelta(days=date.today().weekday())
    result = {"labels": DAY_NAMES}
    for name, start in (("this_week", monday), ("last_week", monday - timedelta(days=7))):
        values = [by_day.get((start + timedelta(days=i)).isoformat()) for i in range(7)]
        result[name] = [round(_mean(v)) if v else None for v in values]
    return result


def unusual_increases(db, dataset, location_id, percent=40, min_people=15, limit=10):
    """Zone-hours in the last 7 days far above that hour's 28-day norm."""
    rows = _zone_hours(db, dataset, 28, location_id)
    groups = defaultdict(list)
    for row in rows:
        groups[(row["zone_id"], row["hour"])].append((row["day"], row["avg"]))
    recent = (date.today() - timedelta(days=7)).isoformat()
    found = []
    for row in rows:
        if row["day"] < recent:
            continue
        others = [v for d, v in groups[(row["zone_id"], row["hour"])] if d != row["day"]]
        if len(others) < 3:
            continue
        usual = _mean(others)
        if row["avg"] - usual >= min_people and row["avg"] >= usual * (1 + percent / 100):
            found.append({"day": row["day"], "hour": f"{row['hour']:02d}:00", "zone": row["zone"],
                          "count": round(row["avg"]), "usual": round(usual),
                          "increase": round(100 * (row["avg"] / max(usual, 1) - 1))})
    found.sort(key=lambda f: (f["day"], f["hour"]), reverse=True)
    return found[:limit]
