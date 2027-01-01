"""Download the YOLO11 nano weights used for person detection."""
import sys
import urllib.request

from config import Config

URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"

target = Config.MODEL_PATH
if target.is_file():
    print(f"Model already present: {target}")
    sys.exit(0)
target.parent.mkdir(parents=True, exist_ok=True)
print(f"Downloading {URL}")
try:
    partial = target.with_suffix(".part")
    urllib.request.urlretrieve(URL, partial)
    partial.replace(target)
except OSError as exc:
    sys.exit(f"Download failed: {exc}\nDownload the file in a browser and save it as {target}")
print(f"Saved to {target}")
