"""
config.py
---------------------------------------------------------------------------
Centralized configuration module for the Unauthorized Motion Detection
System.

All environment-specific values (camera index, motion sensitivity,
cooldown timer, SMTP credentials, storage paths) are loaded from a `.env`
file via python-dotenv. Nothing sensitive is hard-coded anywhere else in
the project - every other module imports settings from this file.
---------------------------------------------------------------------------
"""

import os
from dotenv import load_dotenv

# Load key=value pairs from a .env file (if present) into the process
# environment. If no .env file exists, sensible defaults below are used.
load_dotenv()


def _get_bool(key: str, default: bool) -> bool:
    """Helper to safely parse boolean-like environment variables."""
    value = os.getenv(key)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    """Holds every configurable value used across the application."""

    # ------------------------- Camera Settings -------------------------
    # Index of the webcam to use. 0 is almost always the default/built-in
    # camera on Windows/Linux/Mac.
    CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))

    # Minimum contour area (in pixels) required to classify movement as
    # "motion". Raise this value if the system is too sensitive
    # (e.g. triggering on lighting changes); lower it if it misses motion.
    MOTION_THRESHOLD = int(os.getenv("MOTION_THRESHOLD", "5000"))

    # Number of seconds that must pass between two consecutive alert
    # e-mails, to avoid spamming the inbox for one continuous event.
    COOLDOWN_SECONDS = int(os.getenv("COOLDOWN_SECONDS", "60"))

    # Frames are resized to this width before processing, for consistent
    # CPU usage regardless of the camera's native resolution.
    FRAME_WIDTH = int(os.getenv("FRAME_WIDTH", "640"))

    # Gaussian blur kernel size used to reduce sensor noise before motion
    # comparison. Must be an odd number.
    BLUR_KERNEL_SIZE = int(os.getenv("BLUR_KERNEL_SIZE", "21"))

    # ------------------------- Email / SMTP Settings -------------------------
    SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    RECEIVER_EMAIL = os.getenv("RECEIVER_EMAIL", "")

    # Master switch - lets the system run (log + save images) even if the
    # user has not configured email yet, instead of crashing.
    EMAIL_ALERTS_ENABLED = _get_bool("EMAIL_ALERTS_ENABLED", True)

    # ------------------------- Flask / Web Settings -------------------------
    FLASK_HOST = os.getenv("FLASK_HOST", "0.0.0.0")
    FLASK_PORT = int(os.getenv("FLASK_PORT", "5000"))
    FLASK_DEBUG = _get_bool("FLASK_DEBUG", False)

    # ------------------------- Storage Paths -------------------------
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EVIDENCE_DIR = os.path.join(BASE_DIR, "evidence")
    DATABASE_DIR = os.path.join(BASE_DIR, "database")
    DATABASE_PATH = os.path.join(DATABASE_DIR, "motion_detection.db")

    # How many recent captured images to show on the dashboard.
    RECENT_IMAGES_LIMIT = int(os.getenv("RECENT_IMAGES_LIMIT", "8"))

    @staticmethod
    def ensure_directories() -> None:
        """
        Create the evidence/ and database/ folders if they do not already
        exist. Prevents "FileNotFoundError" crashes on first run or on a
        fresh clone of the repository.
        """
        for folder in (Config.EVIDENCE_DIR, Config.DATABASE_DIR):
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError as exc:
                # If we truly cannot create storage folders, fail loudly
                # and early rather than crashing later mid-capture.
                raise RuntimeError(
                    f"Could not create required folder '{folder}': {exc}"
                ) from exc

    @staticmethod
    def validate_email_config() -> bool:
        """
        Returns True only if the minimum email settings are present.
        Used by mail.py to decide whether it should even attempt to send,
        so we can log a clear warning instead of a confusing SMTP error.
        """
        return bool(
            Config.SMTP_EMAIL and Config.SMTP_PASSWORD and Config.RECEIVER_EMAIL
        )


# Ensure required folders exist the moment this module is imported anywhere.
Config.ensure_directories()
