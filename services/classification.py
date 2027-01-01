"""Single source of truth for Green / Yellow / Red classification."""

LABELS = {"green": "Low", "yellow": "Moderate", "red": "High"}


def classify(count, capacity, settings):
    percent = 100.0 * count / capacity if capacity else 0.0
    if percent < settings["green_max"]:
        return "green"
    if percent <= settings["yellow_max"]:
        return "yellow"
    return "red"


def describe(zone_row, count, settings):
    status = classify(count, zone_row["capacity"], settings)
    return {"zone_id": zone_row["id"], "zone": zone_row["name"], "count": int(count),
            "capacity": zone_row["capacity"],
            "percent": round(100 * count / zone_row["capacity"]),
            "status": status, "label": LABELS[status]}
