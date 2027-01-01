from urllib.parse import urlsplit

from flask import Blueprint, redirect, render_template, request, session, url_for

from routes.helpers import ext
from services import security

bp = Blueprint("auth", __name__)


def _sign_in(user):
    session.clear()                 # prevents session fixation
    session.permanent = True
    session["user_id"] = user["id"]
    session["fp"] = security.session_fingerprint(user)


def _safe_next(target):
    parts = urlsplit(target or "")
    if not parts.scheme and not parts.netloc and parts.path.startswith("/admin") and "\\" not in target:
        return target
    return url_for("pages.overview")


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    """First run only: create the administrator from the computer running the app."""
    db = ext("db")
    if security.has_admin(db):
        return redirect(url_for("auth.login"))
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return render_template("login.html", setup=True, blocked=True), 403
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        error = security.validate_credentials(username, password)
        if not error and password != request.form.get("confirm", ""):
            error = "The two passwords do not match."
        if not error:
            security.create_admin(db, username, password)
            _sign_in(db.one("SELECT * FROM users WHERE username = ?", (username,)))
            return redirect(url_for("pages.overview"))
    return render_template("login.html", setup=True, error=error), 400 if error else 200


@bp.route("/login", methods=["GET", "POST"])
def login():
    db = ext("db")
    if not security.has_admin(db):
        return redirect(url_for("auth.setup"))
    if security.current_user():
        return redirect(url_for("pages.overview"))
    error, status = None, 200
    if request.method == "POST":
        ip = request.remote_addr
        if security.locked_out(ip):
            error, status = "Too many failed attempts. Wait one minute and try again.", 429
        else:
            user = security.authenticate(db, request.form.get("username", "").strip(),
                                         request.form.get("password", "")[:128], ip)
            if user:
                _sign_in(user)
                return redirect(_safe_next(request.args.get("next")))
            error, status = "Incorrect username or password.", 401
    return render_template("login.html", setup=False, error=error), status


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("pages.landing"))
