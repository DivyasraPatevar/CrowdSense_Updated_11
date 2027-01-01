"""Run with:  python -m pytest -q"""
import io
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from detection.detector import availability  # noqa: E402
from detection.zones import assign_zone, clean_regions, count_by_zone  # noqa: E402
from models import repositories as repo  # noqa: E402
from services import security  # noqa: E402
from services.classification import classify  # noqa: E402
from services.recommendations import RecommendationEngine  # noqa: E402

PASSWORD = "Str0ng-pass!"


@pytest.fixture
def app(tmp_path):
    security._failures.clear()
    application = create_app({
        "INSTANCE_DIR": tmp_path, "DATABASE": tmp_path / "test.db",
        "UPLOAD_DIR": tmp_path / "uploads", "ENABLE_SIMULATOR": False, "TESTING": True})
    yield application
    application.extensions["detector"].stop()


@pytest.fixture
def client(app):
    return app.test_client()


def token(client, url="/login"):
    client.get(url)
    with client.session_transaction() as s:
        return s["csrf"]


def headers(client):
    with client.session_transaction() as s:
        return {"X-CSRF-Token": s["csrf"]}


@pytest.fixture
def admin(app, client):
    security.create_admin(app.extensions["db"], "admin", PASSWORD)
    response = client.post("/login", data={"username": "admin", "password": PASSWORD,
                                           "csrf_token": token(client)})
    assert response.status_code == 302
    client.get("/admin")
    return client


def first_zone(app):
    return repo.zones(app.extensions["db"], 1)[0]


# ---- database, demo data, pages ------------------------------------------
def test_database_and_sample_data(app):
    db = app.extensions["db"]
    assert len(repo.locations(db)) == 2
    assert [z["name"] for z in repo.zones(db, 1)] == [z[0] for z in Config.ZONES]
    modes = {r["mode"] for r in db.query("SELECT DISTINCT mode FROM readings")}
    assert modes == {"sample"}          # never pretends to be camera data


def test_public_pages_and_links(client):
    for url in ("/", "/public"):
        html = client.get(url).get_data(as_text=True)
        for link in set(re.findall(r'(?:href|src)="(/[^"#]*)', html)):
            assert client.get(link).status_code in (200, 302), link
    data = client.get("/api/public/overview?location=1").get_json()
    assert data["source"]["mode"] == "simulated" and "SIMULATED" in data["source"]["message"]
    assert data["total"] == sum(z["count"] for z in data["zones"]) and len(data["zones"]) == 6
    history = client.get("/api/public/history?location=1").get_json()
    assert history["peaks"] and history["outlook"] and len(history["daily"]["labels"]) == 7
    assert client.get("/api/public/overview?location=99").status_code == 404


def test_admin_requires_login(client):
    assert client.get("/admin").status_code == 302
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/detection/stream").status_code == 401


def test_all_admin_pages_and_apis(admin):
    for url in ("/admin", "/admin/analytics", "/admin/alerts", "/admin/cameras",
                "/admin/zones", "/admin/settings"):
        response = admin.get(url)
        assert response.status_code == 200, url
        for link in set(re.findall(r'(?:href|src)="(/[^"#]*)', response.get_data(as_text=True))):
            assert admin.get(link).status_code in (200, 302), link
    for dataset in ("demo", "ai"):
        for name in ("overview", "analytics", "alerts", "export.csv"):
            assert admin.get(f"/api/admin/{name}?location=1&dataset={dataset}").status_code == 200
    assert admin.get("/api/admin/overview?dataset=ai").get_json()["zones"] == []
    assert admin.get("/api/admin/overview?dataset=bad").status_code == 400


# ---- security --------------------------------------------------------------
def test_setup_login_logout(client):
    csrf = token(client, "/setup")
    response = client.post("/setup", data={"username": "boss", "password": PASSWORD,
                                           "confirm": PASSWORD, "csrf_token": csrf})
    assert response.status_code == 302 and client.get("/admin").status_code == 200
    assert client.post("/logout", data={"csrf_token": headers(client)["X-CSRF-Token"]}).status_code == 302
    assert client.get("/admin").status_code == 302
    csrf = token(client)
    bad = client.post("/login", data={"username": "boss", "password": "wrong-pass", "csrf_token": csrf})
    assert bad.status_code == 401


def test_password_hashed_and_lockout(app, client):
    db = app.extensions["db"]
    security.create_admin(db, "admin", PASSWORD)
    assert PASSWORD not in db.one("SELECT password_hash FROM users")["password_hash"]
    csrf = token(client)
    codes = [client.post("/login", data={"username": "admin", "password": "nope-nope",
                                         "csrf_token": csrf}).status_code for _ in range(6)]
    assert codes[-1] == 429


def test_csrf_and_open_redirect(app, client):
    security.create_admin(app.extensions["db"], "admin", PASSWORD)
    assert client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code == 400
    response = client.post("/login?next=https://evil.example/", data={
        "username": "admin", "password": PASSWORD, "csrf_token": token(client)})
    assert response.headers["Location"].endswith("/admin")


def test_change_password(admin):
    h = headers(admin)
    assert admin.post("/api/admin/password", headers=h, json={
        "current_password": "bad", "new_password": "Another-pass1"}).status_code == 400
    assert admin.post("/api/admin/password", headers=h, json={
        "current_password": PASSWORD, "new_password": "Another-pass1"}).status_code == 200
    assert admin.get("/api/admin/zones").status_code == 200


# ---- classification, zones, settings ---------------------------------------
def test_classification_thresholds():
    s = {"green_max": 50, "yellow_max": 80}
    assert [classify(n, 100, s) for n in (0, 49, 50, 80, 81, 120)] == \
        ["green", "green", "yellow", "yellow", "red", "red"]


def test_region_assignment():
    regions = {"1": [0, 0, 1, 1], "2": [0, 0, 0.5, 0.5]}
    assert assign_zone(0.2, 0.2, regions) == 2 and assign_zone(0.8, 0.8, regions) == 1
    counts, outside = count_by_zone([[0, 0, 10, 40], [80, 0, 90, 90]], 100, 100,
                                    {"3": [0, 0, 0.5, 0.5]})
    assert counts == {3: 1} and outside == 1
    with pytest.raises(ValueError):
        clean_regions({"9": [0, 0, 1, 1]}, {1})


def test_zone_management_and_validation(admin, app):
    h = headers(admin)
    zone = first_zone(app)
    url = f"/api/admin/zones/{zone['id']}"
    assert admin.put(url, headers=h, json={"name": "Gate", "capacity": 10}).status_code == 200
    assert first_zone(app)["capacity"] == 10
    for bad in (0, -5, "12", 1.5, True):
        assert admin.put(url, headers=h, json={"name": "Gate", "capacity": bad}).status_code == 400
    added = admin.post("/api/admin/zones", headers=h,
                       json={"location_id": 1, "name": "Footbridge", "capacity": 50})
    assert added.status_code == 201
    assert admin.post("/api/admin/zones", headers=h, json={
        "location_id": 1, "name": "footbridge", "capacity": 5}).status_code == 409
    assert admin.delete(f"/api/admin/zones/{added.get_json()['id']}", headers=h).status_code == 200


def test_configurable_thresholds(admin):
    h = headers(admin)
    values = admin.get("/api/admin/settings").get_json()
    assert admin.post("/api/admin/settings", headers=h,
                      json={**values, "green_max": 90}).status_code == 400
    assert admin.post("/api/admin/settings", headers=h,
                      json={**values, "green_max": 10, "yellow_max": 20}).status_code == 200
    assert admin.get("/api/public/overview").get_json()["thresholds"]["yellow_max"] == 20


# ---- alerts and simulation --------------------------------------------------
def test_alert_types_and_resolution(app):
    db, engine = app.extensions["db"], app.extensions["alerts"]
    zone, settings = first_zone(app), repo.settings(db)
    db.execute("DELETE FROM alerts")
    engine.reset("demo")
    cap = zone["capacity"]
    engine.evaluate(zone, 10, "demo", settings, average=20, now=1000)
    engine.evaluate(zone, cap, "demo", settings, average=20, now=1010)
    engine.evaluate(zone, cap, "demo", settings, average=20, now=1010 + settings["sustained_seconds"])
    open_types = lambda: {r["type"] for r in db.query(
        "SELECT type FROM alerts WHERE resolved_at IS NULL AND zone_id=?", (zone["id"],))}
    assert {"capacity", "sustained", "above_average"} <= open_types()
    assert db.query("SELECT 1 AS x FROM alerts WHERE type='surge'")
    engine.evaluate(zone, 5, "demo", settings, average=20, now=2000)
    assert open_types() == set()


def test_simulation_and_surge(app, admin):
    simulator, db = app.extensions["simulator"], app.extensions["db"]
    zone = first_zone(app)
    before = simulator.current(zone["id"])
    assert admin.post("/api/admin/demo/surge", headers=headers(admin),
                      json={"zone_id": zone["id"]}).status_code == 200
    for _ in range(12):
        simulator.tick(save=True)
    assert simulator.current(zone["id"]) > max(before, zone["capacity"] * 0.8)
    assert db.query("SELECT 1 AS x FROM readings WHERE mode='simulated'")
    assert db.query("SELECT 1 AS x FROM alerts WHERE zone_id=? AND type='capacity'", (zone["id"],))


def test_recommendation_engine_low_moderate_high_and_unusual(app):
    db = app.extensions["db"]
    engine = RecommendationEngine(db)
    zones = [
        {"zone_id": 1, "zone": "Entrance", "count": 10, "capacity": 120, "percent": 8, "status": "green", "label": "Low", "average": 20},
        {"zone_id": 2, "zone": "Waiting Hall", "count": 150, "capacity": 250, "percent": 60, "status": "yellow", "label": "Moderate", "average": 120},
        {"zone_id": 3, "zone": "Platform 1", "count": 280, "capacity": 300, "percent": 93, "status": "red", "label": "High", "average": 100},
    ]
    engine.generate(1, "demo", zones)
    rows = engine.list(1, "admin", "demo")
    priorities = {r["priority"] for r in rows}
    assert {"High", "Medium", "Low"} <= priorities
    assert any("deploy additional staff" in r["suggested_action"].lower() for r in rows)
    assert any("Investigate unusual increase" in r["title"] for r in rows)

    public_rows = engine.list(1, "public", "demo")
    assert public_rows
    assert any(r["alternative_status"] for r in public_rows)

    before = len(db.query("SELECT id FROM recommendations"))
    engine.generate(1, "demo", zones)
    assert len(db.query("SELECT id FROM recommendations")) == before


def test_recommendation_api_and_status(admin, app):
    db = app.extensions["db"]
    public = admin.get("/api/public/overview?location=1")
    assert public.status_code == 200
    assert "recommendations" in public.get_json()

    overview = admin.get("/api/admin/overview?location=1&dataset=demo")
    assert overview.status_code == 200
    rows = overview.get_json()["recommendations"]
    assert isinstance(rows, list)
    if rows:
        h = headers(admin)
        rid = rows[0]["id"]
        response = admin.put(f"/api/admin/recommendations/{rid}/status", headers=h,
                             json={"status": "In Progress"})
        assert response.status_code == 200
        stored = db.one("SELECT status FROM recommendations WHERE id=?", (rid,))
        assert stored["status"] == "In Progress"


def test_public_overview_published_video(client, app):
    zone = first_zone(app)
    app.extensions["detector"].state = {
        "state": "running", "source_id": 1, "source": "clip.mp4", "mode": "video",
        "location_id": 1, "location": "Central Railway Station", "loop": False,
        "publish": True, "counts": {zone["id"]: 3},
    }
    response = client.get("/api/public/overview?location=1")
    assert response.status_code == 200
    data = response.get_json()
    assert data["source"]["mode"] == "video"
    assert isinstance(data["recommendations"], list)
    datasets = {r["dataset"] for r in app.extensions["db"].query(
        "SELECT DISTINCT dataset FROM recommendations WHERE resolved_at IS NULL")}
    assert datasets <= {"ai"}


def test_public_overview_keeps_admin_unusual_increase(admin, app):
    zone = first_zone(app)
    app.extensions["simulator"].counts[zone["id"]] = float(zone["capacity"])
    before = admin.get("/api/admin/overview?location=1&dataset=demo").get_json()["recommendations"]
    assert any(r["condition_key"] == f"{zone['id']}:unusual_increase" for r in before)

    assert admin.get("/api/public/overview?location=1").status_code == 200

    after = admin.get("/api/admin/recommendations?location=1&dataset=demo").get_json()
    assert any(r["condition_key"] == f"{zone['id']}:unusual_increase" for r in after)


def test_non_ascii_location_returns_404(client):
    assert client.get("/api/public/overview?location=%C2%B2").status_code == 404


# ---- upload and real AI detection -------------------------------------------
def upload(client, content, name="clip.mp4", authorised="yes"):
    return client.post("/api/admin/sources/upload", headers=headers(client),
                       content_type="multipart/form-data",
                       data={"video": (io.BytesIO(content), name), "location_id": "1",
                             "authorised": authorised})


def test_upload_validation(admin):
    assert upload(admin, b"x", "notes.txt").status_code == 400
    assert upload(admin, b"not really a video").status_code == 400
    assert upload(admin, b"x", authorised="").status_code == 400


@pytest.mark.skipif(not availability(Config.MODEL_PATH)[0], reason="AI libraries or model missing")
def test_video_detection_end_to_end(admin, app, tmp_path):
    clip = Path(__file__).resolve().parent.parent / "test_crowd.mp4"
    if not clip.exists():
        pytest.skip("run: python tools/make_test_video.py")
    created = upload(admin, clip.read_bytes())
    assert created.status_code == 201
    sid, h, zone = created.get_json()["id"], headers(admin), first_zone(app)
    assert admin.get(f"/api/admin/sources/{sid}/snapshot").data[:2] == b"\xff\xd8"
    assert admin.post(f"/api/admin/sources/{sid}/start", headers=h, json={}).status_code == 409
    assert admin.post(f"/api/admin/sources/{sid}/regions", headers=h,
                      json={"regions": {str(zone["id"]): [0, 0, 1, 1]}}).status_code == 200
    assert admin.post(f"/api/admin/sources/{sid}/start", headers=h,
                      json={"loop": False, "publish": True}).status_code == 200
    detector, seen = app.extensions["detector"], 0
    public = None
    for _ in range(600):
        status = detector.status()
        assert status["state"] != "error", status.get("error")
        if status["state"] == "running":
            seen = max(seen, status["counts"][zone["id"]])
            public = public or admin.get("/api/public/overview?location=1").get_json()
        if status["state"] == "finished":
            break
        time.sleep(0.2)
    assert detector.status()["state"] == "finished" and seen >= 2
    assert public["source"]["mode"] == "video" and len(public["zones"]) == 1
    db = app.extensions["db"]
    assert db.query("SELECT 1 AS x FROM readings WHERE mode='video'")
    assert not list(Path(app.config["UPLOAD_DIR"]).iterdir())      # footage deleted
    assert admin.get("/api/public/overview").get_json()["source"]["mode"] == "simulated"
