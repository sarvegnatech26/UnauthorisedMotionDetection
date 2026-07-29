"""
app.py
---------------------------------------------------------------------------
Flask entry point for the Unauthorized Motion Detection System.

Wires together the detector (detector.py), the database (database.py),
and the dashboard front end (templates/index.html + static/). Exposes:

  GET  /                -> renders the dashboard
  GET  /video_feed      -> MJPEG live camera stream
  GET  /api/status      -> JSON: current Safe/Alert status, date/time, counts
  GET  /api/events      -> JSON: recent motion events (for the gallery)
  GET  /evidence/<name> -> serves a specific captured evidence image
---------------------------------------------------------------------------
"""

import os
import atexit
import logging

from flask import Flask, render_template, Response, jsonify, send_from_directory

from config import Config
import database
from detector import detector

# ---------------------------------------------------------------------
# Logging setup - a single consistent format across the whole app.
# ---------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("app")

app = Flask(__name__)


# ---------------------------------------------------------------------
# Startup: initialize database and start the camera/detection thread.
# ---------------------------------------------------------------------
def initialize_system():
    try:
        database.init_db()
    except Exception as exc:  # noqa: BLE001
        logger.critical(
            "Database could not be initialized (%s). The dashboard will "
            "still load, but events cannot be logged until this is fixed.",
            exc,
        )

    try:
        detector.start()
    except Exception as exc:  # noqa: BLE001
        logger.critical("Failed to start motion detector: %s", exc)


initialize_system()


@atexit.register
def cleanup():
    """Ensures the webcam is released when the Flask process exits."""
    logger.info("Shutting down - releasing camera resources.")
    detector.stop()


# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------
@app.route("/")
def index():
    """Renders the main dashboard page."""
    return render_template("index.html")


@app.route("/video_feed")
def video_feed():
    """Streams the live annotated camera feed as multipart JPEG."""
    return Response(
        detector.generate_mjpeg_stream(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.route("/api/status")
def api_status():
    """Returns current system status as JSON, polled by the dashboard's JS."""
    try:
        return jsonify(detector.get_status())
    except Exception as exc:  # noqa: BLE001
        logger.error("Error building status response: %s", exc)
        return jsonify({"error": "Unable to fetch status"}), 500


@app.route("/api/events")
def api_events():
    """Returns the most recent motion events as JSON (for the gallery)."""
    try:
        events = database.get_recent_events()
        # Convert absolute filesystem paths into web-servable URLs.
        for event in events:
            filename = os.path.basename(event["image_path"])
            event["image_url"] = f"/evidence/{filename}"
        return jsonify({"events": events})
    except Exception as exc:  # noqa: BLE001
        logger.error("Error fetching recent events: %s", exc)
        return jsonify({"events": [], "error": "Unable to fetch events"}), 500


@app.route("/evidence/<path:filename>")
def serve_evidence(filename):
    """Safely serves a single evidence image by filename."""
    try:
        return send_from_directory(Config.EVIDENCE_DIR, filename)
    except FileNotFoundError:
        return jsonify({"error": "Image not found"}), 404


# ---------------------------------------------------------------------
# Global error handlers - never show a raw stack trace to the browser.
# ---------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "Resource not found"}), 404


@app.errorhandler(500)
def server_error(_error):
    logger.error("Internal server error occurred.")
    return jsonify({"error": "Internal server error"}), 500


if __name__ == "__main__":
    logger.info(
        "Starting Unauthorized Motion Detection dashboard on http://%s:%s",
        Config.FLASK_HOST, Config.FLASK_PORT,
    )
    # use_reloader=False is important: the reloader would spawn a second
    # process, which would try to open the webcam twice.
    app.run(
        host=Config.FLASK_HOST,
        port=Config.FLASK_PORT,
        debug=Config.FLASK_DEBUG,
        use_reloader=False,
        threaded=True,
    )
