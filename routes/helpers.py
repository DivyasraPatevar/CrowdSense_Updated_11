from flask import abort, current_app, request

from models import repositories as repo


def ext(name):
    return current_app.extensions[name]


def selected_location():
    db = ext("db")
    raw = request.args.get("location", "")
    if not raw:
        return repo.locations(db)[0]
    found = repo.location(db, int(raw)) if raw.isascii() and raw.isdigit() and len(raw) < 10 else None
    if not found:
        abort(404, "Unknown location.")
    return found


def selected_dataset():
    dataset = request.args.get("dataset", "demo")
    if dataset not in repo.DATASET_MODES:
        abort(400, "dataset must be 'demo' or 'ai'.")
    return dataset


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Expected a JSON object.")
    return data


def number(data, key, low, high, integer=False):
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high \
            or (integer and value != int(value)):
        kind = "a whole number" if integer else "a number"
        abort(400, f"{key.replace('_', ' ')} must be {kind} from {low} to {high}.")
    return int(value) if integer else float(value)


def text(data, key, maximum=60):
    value = str(data.get(key, "")).strip()
    if not 1 <= len(value) <= maximum:
        abort(400, f"{key.replace('_', ' ')} must be 1-{maximum} characters.")
    return value
