"""
mail.py
---------------------------------------------------------------------------
Handles composing and sending the "Unauthorized Motion Detected" email
alert, with the captured evidence image attached.

Designed to fail safely: if SMTP credentials are missing, the internet is
down, or authentication fails, this module logs a clear reason and returns
False instead of raising an exception that would crash the detector's
background thread.
---------------------------------------------------------------------------
"""

import os
import socket
import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage

from config import Config

logger = logging.getLogger("mail")


def _build_message(image_path: str, date_str: str, time_str: str) -> MIMEMultipart:
    """Builds the MIME email message with subject, body text, and image attachment."""
    message = MIMEMultipart()
    message["From"] = Config.SMTP_EMAIL
    message["To"] = Config.RECEIVER_EMAIL
    message["Subject"] = "Unauthorized Motion Detected"

    body_text = (
        "Unauthorized motion was detected by your monitoring system.\n\n"
        f"Date: {date_str}\n"
        f"Time: {time_str}\n\n"
        "The image captured at the moment of detection is attached to this email.\n\n"
        "This is an automated message from the Unauthorized Motion Detection System."
    )
    message.attach(MIMEText(body_text, "plain"))

    # Attach the captured evidence image, if it exists on disk.
    try:
        with open(image_path, "rb") as img_file:
            img_data = img_file.read()
            image_attachment = MIMEImage(img_data)
            image_attachment.add_header(
                "Content-Disposition",
                "attachment",
                filename=os.path.basename(image_path),
            )
            message.attach(image_attachment)
    except (FileNotFoundError, OSError) as exc:
        # Still send the email without the attachment rather than losing
        # the alert entirely - the log/database will still have the path.
        logger.warning("Could not attach evidence image '%s': %s", image_path, exc)

    return message


def send_alert_email(image_path: str, date_str: str, time_str: str) -> bool:
    """
    Sends the motion alert email via SMTP over TLS.

    Returns:
        True  -> email sent successfully
        False -> email was skipped or failed (reason is logged)
    """
    if not Config.EMAIL_ALERTS_ENABLED:
        logger.info("Email alerts are disabled in configuration; skipping send.")
        return False

    if not Config.validate_email_config():
        logger.warning(
            "SMTP credentials are not fully configured (SMTP_EMAIL / "
            "SMTP_PASSWORD / RECEIVER_EMAIL). Skipping email alert. "
            "Check your .env file."
        )
        return False

    message = _build_message(image_path, date_str, time_str)

    try:
        # Short timeout so a dead network doesn't hang the detector thread.
        with smtplib.SMTP(Config.SMTP_SERVER, Config.SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(Config.SMTP_EMAIL, Config.SMTP_PASSWORD)
            server.sendmail(
                Config.SMTP_EMAIL, Config.RECEIVER_EMAIL, message.as_string()
            )
        logger.info("Alert email sent successfully to %s", Config.RECEIVER_EMAIL)
        return True

    except smtplib.SMTPAuthenticationError as exc:
        logger.error(
            "SMTP authentication failed. Check SMTP_EMAIL/SMTP_PASSWORD "
            "(for Gmail, use an App Password, not your normal password). "
            "Details: %s",
            exc,
        )
        return False

    except (socket.gaierror, socket.timeout, TimeoutError, ConnectionError) as exc:
        logger.error(
            "Could not reach the SMTP server - internet connection may be "
            "unavailable. Details: %s",
            exc,
        )
        return False

    except smtplib.SMTPException as exc:
        logger.error("SMTP error while sending alert email: %s", exc)
        return False

    except Exception as exc:  # noqa: BLE001 - last-resort safety net
        logger.error("Unexpected error while sending alert email: %s", exc)
        return False
