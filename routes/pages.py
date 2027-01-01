from flask import Blueprint, render_template

from services.security import login_required

bp = Blueprint("pages", __name__)


@bp.get("/")
def landing():
    return render_template("landing.html")


@bp.get("/public")
def public():
    return render_template("public.html")


ADMIN_PAGES = {"overview": "Live Overview", "analytics": "Analytics", "alerts": "Alerts",
               "cameras": "Cameras & AI Detection", "zones": "Zone Management", "settings": "Settings"}


def admin_view(page):
    @login_required
    def view():
        return render_template(f"admin/{page}.html", page=page, title=ADMIN_PAGES[page],
                               pages=ADMIN_PAGES)
    return view


for _page in ADMIN_PAGES:
    bp.add_url_rule("/admin" if _page == "overview" else f"/admin/{_page}", _page, admin_view(_page))
