"""Central configuration. Values here are defaults; thresholds, capacities and
alert rules are stored in SQLite and editable from the Authority Dashboard."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    INSTANCE_DIR = BASE_DIR / "instance"
    DATABASE = INSTANCE_DIR / "crowdsense.db"
    UPLOAD_DIR = BASE_DIR / "uploads"

    HOST = os.environ.get("CROWDSENSE_HOST", "127.0.0.1")
    PORT = int(os.environ.get("CROWDSENSE_PORT", "5000"))

    MAX_CONTENT_LENGTH = 500 * 1024 * 1024  # 500 MB upload limit
    ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # AI detection
    MODEL_PATH = Path(os.environ.get("CROWDSENSE_MODEL",
                                     BASE_DIR / "detection" / "weights" / "yolo11n.pt"))
    DETECTION_CONFIDENCE = 0.30
    DETECTION_IMAGE_SIZE = 640
    AI_SAVE_INTERVAL = 5        # seconds between stored AI readings

    # Demonstration (simulated) mode
    ENABLE_SIMULATOR = True
    SIM_TICK_SECONDS = 5
    SIM_SAVE_INTERVAL = 30      # seconds between stored simulated readings
    SAMPLE_HISTORY_DAYS = 28
    RETENTION_DAYS = 90

    # Default editable settings
    DEFAULT_SETTINGS = {
        "green_max": 50,            # Green below this % of capacity
        "yellow_max": 80,           # Yellow up to this %, Red above
        "surge_percent": 35,        # rise (%) inside the window that counts as a surge
        "surge_min_people": 12,     # ...and at least this many extra people
        "surge_window": 60,         # seconds
        "sustained_seconds": 120,   # Red for this long = sustained overcrowding
        "above_avg_percent": 40,    # % above historical average
        "above_avg_min_people": 15,
    }

    LOCATIONS = ["Central Railway Station", "North Junction Station"]
    # name, capacity, popularity factor used by the simulator
    ZONES = [
        ("Entrance", 120, 0.95),
        ("Waiting Hall", 250, 1.00),
        ("Platform 1", 300, 1.05),
        ("Platform 2", 300, 0.75),
        ("Ticket Counter", 80, 1.10),
        ("Exit Area", 150, 0.70),
    ]
