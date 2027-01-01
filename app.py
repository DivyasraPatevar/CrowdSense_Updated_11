"""CrowdSense - From Surveillance to Crowd Intelligence.

    python app.py                     start the web application
    python app.py --reset-password    reset the administrator password
"""
import argparse
import getpass
import logging
import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from config import Config
from database import Database
from detection.pipeline import DetectionManager
from routes import admin_api, auth, pages, public_api
from services import security
from services.alerts import AlertEngine
from services.recommendations import RecommendationEngine
from services.simulator import Simulator, seed_history


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(overrides or {})
    instance = Path(app.config["INSTANCE_DIR"])
    app.config["SECRET_KEY"] = security.load_secret_key(instance)

    db = Database(app.config["DATABASE"])
    db.initialise(app.config)
    # Privacy: uploaded footage is temporary and never survives a restart.
    upload_dir = Path(app.config["UPLOAD_DIR"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    for item in upload_dir.iterdir():
        if item.is_file() and item.name != ".gitkeep":
            item.unlink(missing_ok=True)
    db.execute("UPDATE sources SET path = NULL")
    db.execute("UPDATE alerts SET resolved_at = updated_at WHERE resolved_at IS NULL")

    # Optional cloud bootstrap: create the first admin when /setup is unreachable remotely.
    admin_user = os.environ.get("CROWDSENSE_ADMIN_USERNAME", "").strip()
    admin_pass = os.environ.get("CROWDSENSE_ADMIN_PASSWORD", "")
    if admin_user and admin_pass and not security.has_admin(db):
        problem = security.validate_credentials(admin_user, admin_pass)
        if problem:
            app.logger.warning("Skipping env admin bootstrap: %s", problem)
        else:
            security.create_admin(db, admin_user, admin_pass)

    alerts = AlertEngine(db)
    recommendations = RecommendationEngine(db)
    simulator = Simulator(db, alerts, app.config["SIM_TICK_SECONDS"],
                          app.config["SIM_SAVE_INTERVAL"], app.config["RETENTION_DAYS"])
    seed_history(db, app.config["SAMPLE_HISTORY_DAYS"])
    app.extensions.update(db=db, alerts=alerts, recommendations=recommendations, simulator=simulator,
                          detector=DetectionManager(db, alerts, app.config))
    if app.config["ENABLE_SIMULATOR"]:
        simulator.start()
    else:
        simulator.tick(save=False)

    for blueprint in (pages.bp, auth.bp, public_api.bp, admin_api.bp):
        app.register_blueprint(blueprint)

    app.before_request(security.check_csrf)

    @app.context_processor
    def inject():
        return {"csrf_token": security.csrf_token, "current_user": security.current_user()}

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if request.path.startswith(("/api/", "/admin")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Exception)
    def handle_error(error):
        if isinstance(error, HTTPException):
            code, message = error.code, error.description
            if code == 413:
                message = "The file is too large (maximum 500 MB)."
        else:
            app.logger.exception("Unhandled error")
            code, message = 500, "Something went wrong on the server. See the terminal for details."
        if request.path.startswith("/api/"):
            return jsonify(error=message), code
        return render_template("error.html", code=code, message=message), code

    return app


def reset_password():
    """Touches only the users table, so it is safe while the server is running."""
    db = Database(Config.DATABASE)
    user = db.one("SELECT * FROM users ORDER BY id LIMIT 1") if Path(db.path).is_file() else None
    if not user:
        print("No administrator yet. Start the app and open http://127.0.0.1:5000/setup")
        return
    password = getpass.getpass(f"New password for '{user['username']}': ")
    problem = security.validate_credentials(user["username"], password)
    if problem:
        print(problem)
        return
    db.execute("UPDATE users SET password_hash=? WHERE id=?",
               (generate_password_hash(password), user["id"]))
    print("Password updated.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CrowdSense server")
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.reset_password:
        reset_password()
    else:
        application = create_app()
        host, port = application.config["HOST"], application.config["PORT"]
        print(f"\n  CrowdSense is running:  http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}\n")
        application.run(host=host, port=port, threaded=True, debug=False)
