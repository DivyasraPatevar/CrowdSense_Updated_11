"""Password hashing, sessions, CSRF protection and login throttling."""
import secrets
import time
from collections import defaultdict
from functools import wraps

from flask import abort, current_app, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import now_str

MIN_PASSWORD = 8
_failures = defaultdict(list)
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


def load_secret_key(instance_dir):
    path = instance_dir / "secret.key"
    if not path.exists():
        instance_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def has_admin(db):
    return db.one("SELECT 1 AS x FROM users") is not None


def validate_credentials(username, password):
    if not (3 <= len(username) <= 32) or not username.replace("_", "").isalnum():
        return "Username must be 3-32 letters, numbers or underscores."
    if not (MIN_PASSWORD <= len(password) <= 128):
        return f"Password must be {MIN_PASSWORD}-128 characters."
    return None


def create_admin(db, username, password):
    db.execute("INSERT INTO users (username, password_hash, created_at) VALUES (?,?,?)",
               (username, generate_password_hash(password), now_str()))


def locked_out(ip):
    _failures[ip] = [t for t in _failures[ip] if time.time() - t < 60]
    return len(_failures[ip]) >= 5


def authenticate(db, username, password, ip):
    user = db.one("SELECT * FROM users WHERE username = ?", (username,))
    valid = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
    if user and valid:
        _failures.pop(ip, None)
        return user
    _failures[ip].append(time.time())
    return None


def session_fingerprint(user):
    """Changes with the password, so a password change ends other sessions."""
    return user["password_hash"][-16:]


def current_user():
    uid = session.get("user_id")
    if uid is None:
        return None
    user = current_app.extensions["db"].one("SELECT * FROM users WHERE id = ?", (uid,))
    if not user or session.get("fp") != session_fingerprint(user):
        return None
    return user


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(24)
    return session["csrf"]


def check_csrf():
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400, "Your session token is missing or expired. Reload the page and try again.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            if request.path.startswith("/api/"):
                return jsonify(error="Login required."), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped
