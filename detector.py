"""
detector.py
---------------------------------------------------------------------------
Core motion-detection engine for the Unauthorized Motion Detection System.

Runs a continuous capture/analysis loop on a background thread so the
Flask web server (app.py) stays responsive at all times. Responsibilities:

  1. Open and read from the webcam (with automatic retry if unavailable).
  2. Detect motion using OpenCV background subtraction (MOG2).
  3. Draw live overlays (bounding boxes + status text) for the dashboard.
  4. On motion: save a timestamped evidence image, log it to SQLite, and
     fire an email alert - respecting a configurable cooldown so one
     continuous event doesn't spam dozens of emails.
  5. Expose thread-safe getters (status, counts, latest frame) that
     app.py's Flask routes read from.
---------------------------------------------------------------------------
"""

import os
import cv2
import time
import logging
import threading
from datetime import datetime

from config import Config
import database
import mail

logger = logging.getLogger("detector")


class MotionDetector:
    """
    Encapsulates webcam capture, motion analysis, evidence saving, email
    alerting, and the shared state read by the Flask dashboard.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._capture = None
        self._background_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=50, detectShadows=True
        )

        # ---- Shared state (protected by self._lock) ----
        self._latest_frame = None          # Most recent JPEG-encoded frame bytes
        self._status = "Initializing"      # "Safe" | "Alert" | "Camera Error" | "Initializing"
        self._camera_available = False
        self._last_alert_time = 0.0        # Monotonic timestamp of the last sent alert
        self._total_events = database.get_total_events()
        self._last_capture_path = None

        self._running = False
        self._thread = None

    # ------------------------------------------------------------------
    # Public lifecycle controls
    # ------------------------------------------------------------------
    def start(self):
        """Starts the background capture/detection thread."""
        if self._running:
            logger.warning("Detector already running; ignoring duplicate start().")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        logger.info("Motion detector thread started.")

    def stop(self):
        """Stops the detection loop and releases the camera cleanly."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._capture is not None:
            self._capture.release()
        logger.info("Motion detector stopped and camera released.")

    # ------------------------------------------------------------------
    # Public read-only accessors used by Flask routes
    # ------------------------------------------------------------------
    def get_status(self) -> dict:
        """Returns a snapshot of current detection state for the /api/status route."""
        with self._lock:
            now = datetime.now()
            return {
                "status": self._status,
                "camera_available": self._camera_available,
                "date": now.strftime("%Y-%m-%d"),
                "time": now.strftime("%H:%M:%S"),
                "total_events": self._total_events,
                "last_capture": (
                    os.path.basename(self._last_capture_path)
                    if self._last_capture_path
                    else None
                ),
            }

    def generate_mjpeg_stream(self):
        """
        Generator that yields multipart JPEG frames for Flask's
        `Response(..., mimetype='multipart/x-mixed-replace; boundary=frame')`.
        Used to serve the live camera feed to the browser.
        """
        while True:
            with self._lock:
                frame_bytes = self._latest_frame
            if frame_bytes is None:
                # No frame yet (camera still starting or unavailable) -
                # send a small idle delay instead of a tight busy-loop.
                time.sleep(0.1)
                continue
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n"
            )
            time.sleep(0.03)  # ~30 fps cap on the streamed feed

    # ------------------------------------------------------------------
    # Internal: camera management
    # ------------------------------------------------------------------
    def _open_camera(self) -> bool:
        """Attempts to (re)open the configured webcam. Returns True on success."""
        try:
            if self._capture is not None:
                self._capture.release()
            # cv2.CAP_DSHOW improves reliability/startup speed on Windows.
            backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
            self._capture = cv2.VideoCapture(Config.CAMERA_INDEX, backend)
            if not self._capture.isOpened():
                raise IOError(f"Camera index {Config.CAMERA_INDEX} could not be opened.")
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("Camera unavailable: %s", exc)
            self._capture = None
            return False

    # ------------------------------------------------------------------
    # Internal: main loop
    # ------------------------------------------------------------------
    def _run_loop(self):
        """Main background loop: capture -> analyze -> stream -> alert."""
        previous_gray_frame = None
        camera_retry_delay = 3  # seconds between reconnect attempts

        while self._running:
            # --- Ensure camera is open; retry with backoff if not ---
            if self._capture is None or not self._capture.isOpened():
                if self._open_camera():
                    with self._lock:
                        self._camera_available = True
                        self._status = "Safe"
                    previous_gray_frame = None
                else:
                    with self._lock:
                        self._camera_available = False
                        self._status = "Camera Error"
                        self._latest_frame = None
                    time.sleep(camera_retry_delay)
                    continue

            success, frame = self._capture.read()
            if not success or frame is None:
                logger.warning("Failed to read frame from camera; will retry.")
                with self._lock:
                    self._camera_available = False
                    self._status = "Camera Error"
                if self._capture is not None:
                    self._capture.release()
                self._capture = None
                time.sleep(camera_retry_delay)
                continue

            # --- Preprocess frame ---
            frame = self._resize_frame(frame)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (Config.BLUR_KERNEL_SIZE, Config.BLUR_KERNEL_SIZE), 0)

            # --- Motion analysis via background subtraction ---
            fg_mask = self._background_subtractor.apply(gray)
            fg_mask = cv2.threshold(fg_mask, 244, 255, cv2.THRESH_BINARY)[1]
            fg_mask = cv2.dilate(fg_mask, None, iterations=2)
            contours, _ = cv2.findContours(
                fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )

            motion_detected = False
            for contour in contours:
                if cv2.contourArea(contour) < Config.MOTION_THRESHOLD:
                    continue
                motion_detected = True
                (x, y, w, h) = cv2.boundingRect(contour)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)

            # --- Overlay status text/timestamp on the visible frame ---
            now = datetime.now()
            display_status = "ALERT: Motion Detected" if motion_detected else "Safe"
            color = (0, 0, 255) if motion_detected else (0, 200, 0)
            cv2.putText(
                frame, display_status, (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2,
            )
            cv2.putText(
                frame, now.strftime("%Y-%m-%d %H:%M:%S"), (10, frame.shape[0] - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
            )

            # --- Encode frame for MJPEG streaming ---
            encode_success, buffer = cv2.imencode(".jpg", frame)
            if encode_success:
                with self._lock:
                    self._latest_frame = buffer.tobytes()

            # --- Handle motion event (evidence + email + db), respecting cooldown ---
            if motion_detected:
                with self._lock:
                    self._status = "Alert"
                self._handle_motion_event(frame, now)
            else:
                with self._lock:
                    self._status = "Safe"

            time.sleep(0.01)  # yield briefly to avoid pegging a CPU core

    # ------------------------------------------------------------------
    # Internal: helper methods
    # ------------------------------------------------------------------
    def _resize_frame(self, frame):
        """Resizes frame to a consistent width for stable performance."""
        height, width = frame.shape[:2]
        if width == 0:
            return frame
        ratio = Config.FRAME_WIDTH / float(width)
        new_size = (Config.FRAME_WIDTH, int(height * ratio))
        return cv2.resize(frame, new_size)

    def _handle_motion_event(self, frame, timestamp: datetime):
        """
        Saves the evidence image, logs it to the database, and sends an
        email alert - only if the cooldown period has elapsed.
        """
        now_epoch = time.time()
        with self._lock:
            time_since_last_alert = now_epoch - self._last_alert_time
            cooldown_active = time_since_last_alert < Config.COOLDOWN_SECONDS

        if cooldown_active:
            # Motion is still happening, but we already alerted recently.
            return

        # Reserve the cooldown slot immediately to prevent a race where two
        # frames both pass the check before the timestamp is updated.
        with self._lock:
            self._last_alert_time = now_epoch

        date_str = timestamp.strftime("%Y-%m-%d")
        time_str = timestamp.strftime("%H-%M-%S")
        filename = f"motion_{date_str}_{time_str}.jpg"
        filepath = os.path.join(Config.EVIDENCE_DIR, filename)

        try:
            saved = cv2.imwrite(filepath, frame)
            if not saved:
                raise IOError("cv2.imwrite returned False")
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to save evidence image '%s': %s", filepath, exc)
            return

        logger.info("Motion detected! Evidence saved to %s", filepath)

        # Log to database (independent of whether the email later succeeds).
        db_success = database.insert_event(
            date=timestamp.strftime("%Y-%m-%d"),
            time=timestamp.strftime("%H:%M:%S"),
            image_path=filepath,
            status="Alert",
        )
        with self._lock:
            self._last_capture_path = filepath
            if db_success:
                self._total_events = database.get_total_events()

        # Send email in its own thread so a slow/broken SMTP connection
        # never blocks the video feed or the detection loop.
        threading.Thread(
            target=mail.send_alert_email,
            args=(filepath, timestamp.strftime("%Y-%m-%d"), timestamp.strftime("%H:%M:%S")),
            daemon=True,
        ).start()


# A single shared detector instance used across the Flask app.
detector = MotionDetector()
