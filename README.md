# CrowdSense - AI-Powered Real-Time Crowd Intelligence Platform
*From Surveillance to Crowd Intelligence.*

## Overview
A local web application that detects people in video, counts them per station zone, raises
overcrowding alerts and analyses crowd history. It has a public dashboard for visitors and a
password-protected dashboard for authorities.

## Problem statement
Busy places such as railway stations often learn about dangerous crowding only when someone
notices it on a screen or on the floor. Visitors have no way to know which areas are busy.

## Proposed solution
Turn authorised video into anonymous zone counts, compare them with capacity and history, and
show each audience what it needs: guidance for visitors, alerts and analytics for staff.

## Features
- Landing page, Public Dashboard and Authority Dashboard (laptop and mobile layouts)
- YOLO11 nano person detection with ByteTrack tracking, from uploaded video or webcam
- Zone regions drawn on the first video frame; people are assigned by foot position
- Green / Yellow / Red status with configurable thresholds and capacities
- Alerts: over threshold, sudden increase, sustained overcrowding, far above average
- Trends, daily and weekly comparison, peak hours, expected levels, unusual increases, CSV export
- AI-powered Recommended Actions for visitors and authorities, stored in SQLite with status workflow
- Demonstration mode with sample history, live simulated counts and a "simulate surge" button
- Privacy and security measures (see below)

## Technology stack
HTML5, CSS3, JavaScript, Chart.js 4.4 (bundled, works offline), Python, Flask 3,
Ultralytics YOLO11n, OpenCV, ByteTrack, SQLite.

## Folder structure
```
CrowdSense/
  app.py              application entry point
  config.py           defaults
  download_model.py   fetches the YOLO weights if missing
  setup_windows.bat / run.bat
  database/           SQLite schema and connection wrapper
  models/             data-access functions
  routes/             pages, login, public API, admin API
  services/           classification, alerts, simulator, security
  detection/          YOLO detector, zone geometry, video pipeline, weights/
  analytics/          historical aggregations
  templates/  static/ front end (css, js, images)
  tools/              synthetic test-video generator
  tests/              automated tests
  uploads/            temporary footage (auto-deleted)
  instance/           database and secret key (created on first run)
```

## Installation on Windows 11 (CMD)
1. Install **Python 3.12 (64-bit)** from python.org and tick **Add python.exe to PATH**.
2. Extract the ZIP, open the `CrowdSense` folder in VS Code and open a **Command Prompt**
   terminal (Terminal > New Terminal > Command Prompt).

### Python environment and dependencies
```bat
python -m venv venv
venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```
The download is large (PyTorch), so allow several minutes. Or double-click `setup_windows.bat`.

### YOLO model
`detection\weights\yolo11n.pt` is included. If it is missing:
```bat
python download_model.py
```
To use another model: `set CROWDSENSE_MODEL=C:\path\to\model.pt`

### Database
No setup needed. `instance\crowdsense.db` is created on first run with two fictional stations,
six zones each and 28 days of sample history. To reset everything, stop the app and run:
```bat
del instance\crowdsense.db*
```

## Run
```bat
venv\Scripts\activate.bat
python app.py
```
Open http://127.0.0.1:5000. On the first visit to the Authority Dashboard you create the
administrator account (only possible from the computer running the app). There is no default
password.

Forgotten password:
```bat
python app.py --reset-password
```

## Using the dashboards
**Public:** choose a location to see total, status, zones, less crowded areas, busy hours,
expected levels and trends. **Recommended Actions** suggests accessible, lower-density zones
and off-peak visiting times using current counts and historical patterns.

**Authority:**
| Page | Use |
|---|---|
| Live Overview | Counts, status, current vs average, alert panel, Recommended Actions and demo surge |
| Analytics | Trends, comparisons, peaks, unusual increases, CSV export |
| Alerts | Filter and acknowledge alerts |
| Cameras & AI Detection | Upload video or add webcam, draw zones, start and stop |
| Zone Management | Add, rename, delete zones and set capacities |
| Settings | Thresholds, alert rules, password |

Administrative recommendations are dynamically generated from low/moderate/high status,
historical averages, unusual increases and predicted peak hours. Authorities can set each
recommendation to **Pending**, **In Progress** or **Completed**. Duplicate unresolved actions
are suppressed; recommendations refresh from live dashboard data and stored crowd history.

**Data source** switches between *Demonstration (simulated)* and *AI detection (actual)*.
The two are never mixed.

## Testing AI detection
1. Make a synthetic test clip (or use your own authorised footage):
   ```bat
   python tools\make_test_video.py
   ```
2. Authority Dashboard > **Cameras & AI Detection** > upload `test_crowd.mp4` and confirm
   you are authorised to use it.
3. **Zone regions** > pick a zone, drag over the frame (repeat per zone) > **Save regions**.
4. **Start detection**. Boxes, track IDs and zone counts appear.
5. To see alerts from a small clip, lower that zone's capacity (for example to 3) in Zone
   Management.

The test clip is a moving still photo from the Ultralytics package. It checks that the
pipeline runs; it says nothing about accuracy on real station footage.

Tick **Show on public dashboard** to publish the counts. A recorded video is labelled there as
recorded, not live. Zones the camera does not cover show as "No camera coverage".

**Webcam:** add it on the same page. It must be attached to the computer running CrowdSense.

One analysis runs at a time. On a CPU, frames are skipped so analysis keeps pace with the video.

## Demonstration mode
Always available, even without the AI libraries. `pip install Flask` alone is enough to run it.
Choose *Demonstration* as the data source, then on Live Overview pick a zone and click
**Start surge** to show alerts appearing. "Sustained overcrowding" follows after 2 minutes
(configurable). All such data is labelled sample or simulated.

## Automated tests
```bat
python tools\make_test_video.py
python -m pytest -q
```
The detection test is skipped if the AI libraries, model or test clip are missing.

## Privacy and security
- No facial recognition, biometrics or identity data. Track IDs are temporary and not stored.
- Frames are processed in memory. Only counts and alerts are written to the database.
- Uploaded video is deleted when its source is removed, when a non-looped analysis finishes,
  or at the next app start. Until then it sits in `uploads\`.
- No footage on the public dashboard.
- Hashed passwords, signed HTTP-only session cookies, CSRF tokens, login throttling,
  upload validation and a content security policy.

## Limitations
- Counts are estimates. Occlusion, distance, lighting and camera angle reduce accuracy,
  especially in dense crowds. Do not rely on this alone for safety decisions.
- Capacities are illustrative; set real ones with a qualified person.
- This is a prototype on Flask's built-in server, without HTTPS. Keep it on localhost. Do not
  expose it to the internet without a production server and TLS.
- "Expected" levels are historical averages, not a forecasting model.

## Troubleshooting
| Problem | Fix |
|---|---|
| `python` is not recognised | Reinstall Python with "Add to PATH", or use `py -3.12 -m venv venv` |
| PowerShell blocks activation | Use Command Prompt |
| Torch `DLL load failed` | Install the Microsoft Visual C++ Redistributable (x64) |
| pip fails with long path errors | Move the folder to `C:\CrowdSense` |
| "AI detection is unavailable" | `pip install -r requirements.txt`, then `python download_model.py` |
| Webcam will not open | Close other camera apps; Windows Settings > Privacy & security > Camera; try number 1 |
| Video rejected | Convert it to H.264 MP4 |
| Port 5000 in use | `set CROWDSENSE_PORT=5050` then `python app.py` |
| Few people detected | Use a closer or higher camera, or lower `DETECTION_CONFIDENCE` in `config.py` |

## Licences
Ultralytics YOLO code and the YOLO11 weights are **AGPL-3.0** (or a paid Ultralytics
licence). Check this before distributing or deploying. Chart.js is MIT
(`static/js/vendor/chart.LICENSE.md`).
