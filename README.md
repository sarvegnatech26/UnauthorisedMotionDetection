# Unauthorized Motion Detection System

A production-ready, full-stack motion-detection security system built with
**Python, OpenCV, Flask, and SQLite**. It watches a webcam feed, detects
unauthorized motion, saves timestamped evidence images, sends an email
alert with the image attached, logs every event to a database, and
displays everything on a live responsive web dashboard.

---

## Project Structure

```
UnauthorizedMotionDetection/
│── app.py              # Flask server: routes, startup, shutdown
│── detector.py          # OpenCV motion detection engine (background thread)
│── mail.py              # SMTP email alert sender
│── database.py          # SQLite logging layer
│── config.py             # Centralized .env-based configuration
│── requirements.txt
│── README.md
│── .env.example
│── templates/
│    └── index.html      # Dashboard page
│── static/
│    ├── css/style.css    # Responsive dashboard styling
│    └── js/script.js      # Live polling / DOM updates
│── evidence/             # Captured motion images (auto-created)
│── database/             # motion_detection.db (auto-created)
│── screenshots/           # (optional) app screenshots for docs
```

---

## 1. Requirements

- **Python 3.11+**
- A working **webcam**
- Windows, macOS, or Linux (tested primarily for Windows + VS Code)
- An email account that supports SMTP (Gmail recommended, with an
  **App Password** — see step 3)

---

## 2. Installation

### Step 1 — Get the project
Place the `UnauthorizedMotionDetection/` folder anywhere on your machine
and open it in VS Code.

### Step 2 — Create a virtual environment (recommended)

```bash
python -m venv venv
```

Activate it:

- **Windows (PowerShell):**
  ```powershell
  venv\Scripts\Activate.ps1
  ```
- **Windows (cmd.exe):**
  ```cmd
  venv\Scripts\activate.bat
  ```
- **macOS / Linux:**
  ```bash
  source venv/bin/activate
  ```

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

Packages installed:
| Package | Purpose |
|---|---|
| `Flask` | Web server + dashboard routes |
| `opencv-python` | Webcam capture + motion detection |
| `python-dotenv` | Loads `.env` configuration |
| `numpy` | Required by OpenCV for frame arrays |

### Step 4 — Configure environment variables

1. Copy `.env.example` to a new file named `.env` in the project root.
2. Fill in your SMTP details. **For Gmail:**
   - Turn on 2-Step Verification: https://myaccount.google.com/security
   - Create an App Password: https://myaccount.google.com/apppasswords
   - Use that 16-character app password as `SMTP_PASSWORD` (not your real
     Gmail password).
3. Adjust `MOTION_THRESHOLD` and `COOLDOWN_SECONDS` to taste (see
   Troubleshooting section below).

### Step 5 — Run the application

```bash
python app.py
```

You should see log output like:

```
2026-07-26 ... [INFO] app: Starting Unauthorized Motion Detection dashboard on http://0.0.0.0:5000
2026-07-26 ... [INFO] database: Database initialized successfully at .../database/motion_detection.db
2026-07-26 ... [INFO] detector: Motion detector thread started.
```

Open your browser to **http://localhost:5000**.

---

## 3. Testing Instructions

1. **Camera feed check:** On loading the dashboard, the live feed panel
   should show your webcam image within a few seconds. The status badge
   should read **Safe**.
2. **Motion trigger test:** Wave your hand or walk in front of the camera.
   - The badge should switch to **Alert** (red, pulsing).
   - A red bounding box should appear around the moving region in the
     live feed.
   - Within a second or two, a new file should appear in `evidence/`
     named like `motion_2026-07-26_14-32-10.jpg`.
   - The "Total Motion Events" counter should increment.
   - The image should appear in the "Recent Captured Images" gallery.
3. **Email test:** Check the `RECEIVER_EMAIL` inbox — you should receive
   an email titled **"Unauthorized Motion Detected"** with the date,
   time, and the captured image attached.
4. **Cooldown test:** Keep moving continuously for longer than
   `COOLDOWN_SECONDS`. You should see only **one** email per cooldown
   window, even though the status stays "Alert" the whole time — this
   confirms duplicate-email prevention is working.
5. **Camera-unavailable test:** Disconnect your webcam (or set
   `CAMERA_INDEX` to a number that doesn't exist) and restart the app.
   The badge should show **Camera Error** instead of the app crashing,
   and the video panel should show a friendly fallback message.
6. **Bad SMTP credentials test:** Temporarily set an incorrect
   `SMTP_PASSWORD` in `.env`, trigger motion, and confirm the app logs
   `SMTP authentication failed...` in the console **without crashing**
   — the image is still saved and logged to the database regardless.
7. **No internet test:** Disconnect your network, trigger motion, and
   confirm the app logs a network-unreachable message instead of
   crashing, while evidence saving and database logging still succeed.

---

## 4. How It Works (Architecture)

- **`config.py`** loads all settings once from `.env` and creates the
  `evidence/` and `database/` folders if missing.
- **`detector.py`** runs a daemon thread that continuously reads webcam
  frames, applies an OpenCV `MOG2` background subtractor to isolate
  moving regions, and classifies motion once a contour exceeds
  `MOTION_THRESHOLD` pixels.
- On a valid detection (and only if the cooldown window has elapsed),
  the detector saves the frame to `evidence/`, writes a row to SQLite
  via **`database.py`**, and hands off to **`mail.py`** on a separate
  thread so a slow email server never freezes the video stream.
- **`app.py`** is a thin Flask layer exposing the dashboard page and
  three lightweight JSON/stream endpoints that `static/js/script.js`
  polls every 2–5 seconds to keep the UI live without page reloads.

---

## 5. Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| Badge stuck on "Camera Error" | Webcam in use by another app, or wrong index | Close other apps using the camera; try `CAMERA_INDEX=1` |
| Too many false "Alert" triggers | Threshold too low / lighting changes | Increase `MOTION_THRESHOLD` in `.env` |
| Motion never triggers | Threshold too high | Decrease `MOTION_THRESHOLD` in `.env` |
| No email received | Wrong app password, blocked SMTP port, firewall | Re-check `.env`; confirm port 587 isn't blocked by your network/antivirus |
| `sqlite3.OperationalError: database is locked` | Rare concurrent-write edge case | Restart the app; the system retries via the connection context manager |
| Dashboard shows blank video | Browser blocked mixed content or camera driver issue | Reload the page; check console logs in the terminal |

---

## 6. Security & Privacy Notes

- Never commit your real `.env` file — only `.env.example` should be
  version-controlled.
- Evidence images and the SQLite database contain potentially sensitive
  footage; restrict folder permissions and back them up securely.
- Use an **App Password**, never your primary email account password,
  for SMTP.
