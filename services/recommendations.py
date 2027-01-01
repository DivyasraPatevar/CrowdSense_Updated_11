"""Rule-based, privacy-preserving crowd action recommendations.

The engine consumes only counts, capacities, statuses and historical aggregates.
It is intentionally modular so an ML-backed provider can replace generate() later.
"""
from datetime import datetime

from analytics import history
from database.db import now_str


class RecommendationEngine:
    def __init__(self, db):
        self.db = db

    def _upsert(self, *, location_id, zone_id, audience, dataset, condition_key,
                title, priority, affected_zone, explanation, suggested_action,
                alternative=None, alternative_status=None):
        existing = self.db.one(
            "SELECT id, status FROM recommendations "
            "WHERE location_id=? AND zone_id IS ? AND audience=? AND dataset=? "
            "AND condition_key=? AND resolved_at IS NULL",
            (location_id, zone_id, audience, dataset, condition_key))
        stamp = now_str()
        if existing:
            self.db.execute(
                "UPDATE recommendations SET updated_at=?, title=?, priority=?, affected_zone=?, "
                "explanation=?, suggested_action=?, alternative=?, alternative_status=? WHERE id=?",
                (stamp, title, priority, affected_zone, explanation, suggested_action,
                 alternative, alternative_status, existing["id"]))
            return
        self.db.execute(
            "INSERT INTO recommendations (created_at,updated_at,location_id,zone_id,audience,"
            "dataset,condition_key,title,priority,affected_zone,explanation,suggested_action,"
            "alternative,alternative_status,status,source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (stamp, stamp, location_id, zone_id, audience, dataset, condition_key, title,
             priority, affected_zone, explanation, suggested_action, alternative,
             alternative_status, "Pending", "Actual or demonstration crowd statistics"))

    def _resolve_missing(self, location_id, audience, dataset, active_keys):
        rows = self.db.query(
            "SELECT id, condition_key FROM recommendations "
            "WHERE location_id=? AND audience=? AND dataset=? AND resolved_at IS NULL",
            (location_id, audience, dataset))
        stamp = now_str()
        for row in rows:
            if row["condition_key"] not in active_keys:
                self.db.execute("UPDATE recommendations SET resolved_at=? WHERE id=?", (stamp, row["id"]))

    def generate(self, location_id, dataset, zones):
        settings = self._settings()
        active_admin, active_public = set(), set()
        now = datetime.now()
        profile = history.hourly_profile(self.db, dataset, location_id)
        peak_hours = history.peak_hours(profile)
        peak_set = {p["hour"] for p in peak_hours}

        alternatives = sorted(
            (z for z in zones if z["status"] in ("green", "yellow") and z["percent"] < 80),
            key=lambda z: z["percent"])

        for z in zones:
            zone_id = z["zone_id"]
            count, capacity = z["count"], z["capacity"]
            percent = z["percent"]
            status = z["status"]
            if "average" in z:
                average = z.get("average")
            else:
                hist_avg = history.average_for_now(self.db, zone_id, dataset, now)
                average = None if hist_avg is None else round(hist_avg)
            growth = self._growth(zone_id, dataset)

            key = f"{zone_id}:status:{status}"
            if status == "red":
                active_admin.add(f"admin:{key}")
                active_public.add(f"public:{key}")
                alt = alternatives[0] if alternatives and alternatives[0]["zone_id"] != zone_id else None
                alt_text = alt["zone"] if alt else None
                alt_status = f'{alt["label"]} ({alt["percent"]}% full)' if alt else None
                self._upsert(location_id=location_id, zone_id=zone_id, audience="admin",
                             dataset=dataset, condition_key=key,
                             title=f"High crowd response: {z['zone']}",
                             priority="High", affected_zone=z["zone"],
                             explanation=f"{z['zone']} is {percent}% full ({count}/{capacity}).",
                             suggested_action="Deploy additional staff, monitor entry and exit movement, activate crowd-management procedures, and consider controlled entry only under approved protocols.",
                             alternative=alt_text, alternative_status=alt_status)
                if alt:
                    self._upsert(location_id=location_id, zone_id=zone_id, audience="public",
                                 dataset=dataset, condition_key=key,
                                 title=f"Consider {alt['zone']}",
                                 priority="High", affected_zone=z["zone"],
                                 explanation=f"{z['zone']} is currently High at {percent}% capacity.",
                                 suggested_action=f"Use {alt['zone']} instead if it is accessible and appropriate.",
                                 alternative=alt["zone"],
                                 alternative_status=f'{alt["label"]} ({alt["percent"]}% full)')
            elif status == "yellow":
                active_admin.add(f"admin:{key}")
                active_public.add(f"public:{key}")
                alt = alternatives[0] if alternatives and alternatives[0]["zone_id"] != zone_id else None
                self._upsert(location_id=location_id, zone_id=zone_id, audience="admin",
                             dataset=dataset, condition_key=key,
                             title=f"Increased monitoring: {z['zone']}",
                             priority="Medium", affected_zone=z["zone"],
                             explanation=f"{z['zone']} is Moderate at {percent}% capacity.",
                             suggested_action="Increase monitoring frequency, prepare additional staff if the crowd continues rising, and monitor nearby zones.")
                if alt:
                    self._upsert(location_id=location_id, zone_id=zone_id, audience="public",
                                 dataset=dataset, condition_key=key,
                                 title=f"A less busy option: {alt['zone']}",
                                 priority="Medium", affected_zone=z["zone"],
                                 explanation=f"{z['zone']} is Moderate at {percent}% capacity.",
                                 suggested_action=f"Consider {alt['zone']} for lower crowd density.",
                                 alternative=alt["zone"],
                                 alternative_status=f'{alt["label"]} ({alt["percent"]}% full)')
            else:
                active_admin.add(f"admin:{key}")
                self._upsert(location_id=location_id, zone_id=zone_id, audience="admin",
                             dataset=dataset, condition_key=key,
                             title=f"Normal operations: {z['zone']}",
                             priority="Low", affected_zone=z["zone"],
                             explanation=f"{z['zone']} is Low at {percent}% capacity.",
                             suggested_action="Maintain normal monitoring and consider reallocating staff to busier zones.")
                active_public.add(f"public:{key}")
                self._upsert(location_id=location_id, zone_id=zone_id, audience="public",
                             dataset=dataset, condition_key=key,
                             title=f"Low crowd option: {z['zone']}",
                             priority="Low", affected_zone=z["zone"],
                             explanation=f"{z['zone']} is currently Low at {percent}% capacity.",
                             suggested_action=f"Consider visiting {z['zone']} now if it is accessible and appropriate.",
                             alternative=z["zone"],
                             alternative_status=f'Low ({percent}% full)')

            # Unusual increase is based on live-vs-history and actual growth.
            unusual = (average is not None and (
                count - average >= settings["above_avg_min_people"]
                and count >= average * (1 + settings["above_avg_percent"] / 100)
            )) or growth >= max(settings["above_avg_min_people"], capacity * 0.15)
            if unusual:
                uk = f"{zone_id}:unusual_increase"
                active_admin.add(f"admin:{uk}")
                self._upsert(location_id=location_id, zone_id=zone_id, audience="admin",
                             dataset=dataset, condition_key=uk,
                             title=f"Investigate unusual increase: {z['zone']}",
                             priority="High", affected_zone=z["zone"],
                             explanation=f"{z['zone']} is rising unusually fast"
                                         + (f" ({growth:+d} people since the previous reading)" if growth else "")
                                         + (f"; current count is {count}, usual for this hour is {round(average)}." if average is not None else "."),
                             suggested_action="Investigate the sudden increase, check nearby zones for congestion, and notify the responsible authority if the increase persists.")

        # One predicted-peak recommendation per location/hour.
        if now.hour in peak_set:
            pk = f"predicted_peak:{now.hour}"
            active_admin.add(f"admin:{pk}")
            peak_label = next((p["label"] for p in peak_hours if p["hour"] == now.hour), f"{now.hour:02d}:00")
            self._upsert(location_id=location_id, zone_id=None, audience="admin",
                         dataset=dataset, condition_key=pk,
                         title=f"Prepare for the predicted peak hour",
                         priority="Medium", affected_zone="Location-wide",
                         explanation=f"Historical data indicates {peak_label} is a busy period.",
                         suggested_action="Arrange additional staff in advance, prepare crowd-management resources, and increase monitoring during the expected busy period.")

        # Public peak-hour guidance even when no zone is high.
        next_less_busy = alternatives[0] if alternatives else None
        if peak_hours:
            hours = ", ".join(p["label"] for p in peak_hours[:2])
            key = f"peak_hours:{','.join(str(p['hour']) for p in peak_hours)}"
            active_public.add(f"public:{key}")
            self._upsert(location_id=location_id, zone_id=None, audience="public",
                         dataset=dataset, condition_key=key,
                         title="Plan for a less busy visiting time",
                         priority="Medium", affected_zone="Location-wide",
                         explanation=f"Historical demonstration or recorded patterns show busy periods around {hours}.",
                         suggested_action="Choose a time outside the listed peak periods where practical.",
                         alternative="An off-peak time shown by local historical patterns",
                         alternative_status="Lower historical crowd level")

        self._resolve_missing(location_id, "admin", dataset,
                              {k.split(":", 1)[1] if k.startswith("admin:") else k for k in active_admin})
        self._resolve_missing(location_id, "public", dataset,
                              {k.split(":", 1)[1] if k.startswith("public:") else k for k in active_public})
        return self.list(location_id, audience="both", dataset=dataset)

    def _settings(self):
        return {r["key"]: r["value"] for r in self.db.query("SELECT key,value FROM settings")}

    def _growth(self, zone_id, dataset):
        modes = ("sample", "simulated") if dataset == "demo" else ("video", "webcam")
        rows = self.db.query(
            "SELECT crowd_count FROM readings WHERE zone_id=? AND mode IN (?,?) "
            "ORDER BY timestamp DESC,id DESC LIMIT 2",
            (zone_id, *modes))
        return (rows[0]["crowd_count"] - rows[1]["crowd_count"]) if len(rows) == 2 else 0

    def list(self, location_id, audience="both", dataset="demo", limit=100):
        sql = ("SELECT r.* FROM recommendations r "
               "WHERE r.location_id=? AND r.dataset=? AND r.resolved_at IS NULL")
        args = [location_id, dataset]
        if audience != "both":
            sql += " AND r.audience=?"
            args.append(audience)
        sql += " ORDER BY CASE r.priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,"
        sql += " r.updated_at DESC LIMIT ?"
        return self.db.query(sql, args + [limit])
