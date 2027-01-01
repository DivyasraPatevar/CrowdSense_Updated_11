"""Zone geometry. A region is [x1, y1, x2, y2] in 0..1 frame coordinates."""


def clean_regions(raw, valid_zone_ids):
    """Validate regions sent by the browser; raise ValueError on bad input."""
    if not isinstance(raw, dict) or not raw:
        raise ValueError("Mark at least one zone on the frame.")
    cleaned = {}
    for key, box in raw.items():
        if not str(key).isdigit() or int(key) not in valid_zone_ids:
            raise ValueError("A region refers to a zone that is not at this location.")
        if (not isinstance(box, list) or len(box) != 4
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)):
            raise ValueError("Each region needs four numbers.")
        x1, y1, x2, y2 = (min(1.0, max(0.0, float(v))) for v in box)
        if x2 - x1 < 0.02 or y2 - y1 < 0.02:
            raise ValueError("A region is too small.")
        cleaned[str(int(key))] = [round(v, 4) for v in (x1, y1, x2, y2)]
    return cleaned


def assign_zone(x, y, regions):
    """Zone id containing the point (the smallest region wins when they overlap)."""
    hits = [((b[2] - b[0]) * (b[3] - b[1]), zid) for zid, b in regions.items()
            if b[0] <= x <= b[2] and b[1] <= y <= b[3]]
    return int(min(hits)[1]) if hits else None


def count_by_zone(boxes, width, height, regions):
    """Count people by the position of their feet (bottom-centre of the box)."""
    counts = {int(zid): 0 for zid in regions}
    outside = 0
    for x1, _, x2, y2 in boxes:
        zid = assign_zone((x1 + x2) / 2 / width, min(y2 / height, 1.0), regions)
        if zid is None:
            outside += 1
        else:
            counts[zid] += 1
    return counts, outside
