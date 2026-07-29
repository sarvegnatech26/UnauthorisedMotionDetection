/* ---------------------------------------------------------------------
   script.js
   Client-side logic for the Unauthorized Motion Detection dashboard.
   Polls the Flask JSON APIs and updates the DOM without a page reload.
--------------------------------------------------------------------- */

const STATUS_POLL_INTERVAL_MS = 2000;
const EVENTS_POLL_INTERVAL_MS = 5000;

const statusBadge = document.getElementById("statusBadge");
const statusText = document.getElementById("statusText");
const currentDateEl = document.getElementById("currentDate");
const currentTimeEl = document.getElementById("currentTime");
const totalEventsEl = document.getElementById("totalEvents");
const cameraStateEl = document.getElementById("cameraState");
const clockEl = document.getElementById("clock");
const galleryEl = document.getElementById("gallery");
const videoFeedEl = document.getElementById("videoFeed");

/**
 * Applies the correct badge style/text based on the current status string.
 */
function updateStatusBadge(status) {
    statusBadge.classList.remove("badge-safe", "badge-alert", "badge-error");

    if (status === "Alert") {
        statusBadge.textContent = "Alert";
        statusBadge.classList.add("badge-alert");
    } else if (status === "Camera Error") {
        statusBadge.textContent = "Camera Error";
        statusBadge.classList.add("badge-error");
    } else {
        statusBadge.textContent = "Safe";
        statusBadge.classList.add("badge-safe");
    }
}

/**
 * Fetches /api/status and updates the badge, date/time, and counters.
 */
async function refreshStatus() {
    try {
        const response = await fetch("/api/status", { cache: "no-store" });
        if (!response.ok) throw new Error(`Status request failed: ${response.status}`);
        const data = await response.json();

        updateStatusBadge(data.status);
        statusText.textContent = data.status;
        currentDateEl.textContent = data.date;
        currentTimeEl.textContent = data.time;
        clockEl.textContent = data.time;
        totalEventsEl.textContent = data.total_events;
        cameraStateEl.textContent = data.camera_available ? "Connected" : "Unavailable";
    } catch (err) {
        // Network or server error while polling - degrade gracefully.
        statusText.textContent = "Connection lost";
        cameraStateEl.textContent = "Unknown";
        console.error("Failed to refresh status:", err);
    }
}

/**
 * Fetches /api/events and rebuilds the recent-captures gallery grid.
 */
async function refreshEvents() {
    try {
        const response = await fetch("/api/events", { cache: "no-store" });
        if (!response.ok) throw new Error(`Events request failed: ${response.status}`);
        const data = await response.json();
        const events = data.events || [];

        if (events.length === 0) {
            galleryEl.innerHTML = '<p class="gallery-empty">No motion events captured yet.</p>';
            return;
        }

        galleryEl.innerHTML = events
            .map((event) => `
                <div class="gallery-item">
                    <img src="${event.image_url}" alt="Motion capture at ${event.time}" loading="lazy" />
                    <div class="timestamp">${event.date} &middot; ${event.time}</div>
                </div>
            `)
            .join("");
    } catch (err) {
        console.error("Failed to refresh recent events:", err);
    }
}

/**
 * If the MJPEG video stream connection drops (e.g. camera unplugged),
 * the <img> fires an 'error' event - show a friendly inline message
 * instead of a broken-image icon.
 */
videoFeedEl.addEventListener("error", () => {
    videoFeedEl.alt = "Camera feed unavailable. Check your webcam connection.";
});

// Kick off polling loops immediately, then repeat on interval.
refreshStatus();
refreshEvents();
setInterval(refreshStatus, STATUS_POLL_INTERVAL_MS);
setInterval(refreshEvents, EVENTS_POLL_INTERVAL_MS);
