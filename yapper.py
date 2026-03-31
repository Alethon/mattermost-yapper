#!/usr/bin/env python3
"""
yapper.py — Mattermost WebSocket Yapper
Keeps your Mattermost status "Online" by periodically sending a
user_typing WebSocket event over an authenticated connection.

This script always runs in the foreground.  Use the platform-specific
wrappers to manage it as a background service:
  - Windows:  .\\yapper.ps1 start | stop | status
  - Linux:    ./yapper.sh   start | stop | status  (or systemd)
  - macOS:    launchctl      (see com.yapper.mattermost.plist)

Usage:
    python yapper.py          # run in the foreground
"""

import asyncio
import json
import logging
import os
import random
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests

try:
    import websockets
except ImportError:
    print("ERROR: 'websockets' package not found. Run: pip install websockets requests python-dotenv")
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass  # python-dotenv is optional; fall back to real env vars

# ---------------------------------------------------------------------------
# Configuration (read from environment / .env file)
# ---------------------------------------------------------------------------

MM_URL       = os.environ.get("MM_URL", "").rstrip("/")       # e.g. https://mattermost.example.com
MM_TOKEN     = os.environ.get("MM_TOKEN", "")                 # Personal Access Token
MM_CHANNEL   = os.environ.get("MM_CHANNEL_ID", "")            # Channel ID to "type" in
INTERVAL_SEC = int(os.environ.get("MM_INTERVAL", "240"))      # seconds between pings (default 4 min)
JITTER_PCT   = int(os.environ.get("MM_JITTER_PCT", "25"))     # ±% randomness applied to interval (default 25%)

SCRIPT_DIR = Path(__file__).parent.resolve()
LOG_FILE   = SCRIPT_DIR / "yapper.log"

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def setup_logging() -> logging.Logger:
    logger = logging.getLogger("yapper")
    logger.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    # Rotating file handler (5 MB × 3 backups)
    fh = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Always log to stdout (foreground-only process)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger

# ---------------------------------------------------------------------------
# REST helpers
# ---------------------------------------------------------------------------

def _headers() -> dict:
    return {
        "Authorization": f"Bearer {MM_TOKEN}",
        "Content-Type": "application/json",
    }

def get_me(logger: logging.Logger) -> dict | None:
    """Fetch the current user's profile (id, username, etc.)."""
    try:
        r = requests.get(f"{MM_URL}/api/v4/users/me", headers=_headers(), timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        logger.error("Failed to fetch user profile: %s", e)
        return None


def get_first_channel(logger: logging.Logger) -> str | None:
    """
    Auto-detect a channel ID the user can type in (first Direct Message channel
    or first available team channel). Only used when MM_CHANNEL_ID is not set.
    """
    try:
        # Try direct-message channels first (least disruptive)
        r = requests.get(f"{MM_URL}/api/v4/users/me/channels", headers=_headers(), timeout=15)
        r.raise_for_status()
        channels = r.json()
        # Prefer a DM (type == 'D') or the first channel we find
        for ch in channels:
            if ch.get("type") == "D":
                logger.info("Auto-selected DM channel %s for typing events", ch["id"])
                return ch["id"]
        if channels:
            cid = channels[0]["id"]
            logger.info("Auto-selected channel %s for typing events", cid)
            return cid
    except Exception as e:
        logger.warning("Could not auto-detect channel: %s", e)
    return None

# ---------------------------------------------------------------------------
# WebSocket logic
# ---------------------------------------------------------------------------

async def websocket_loop(channel_id: str, stop_event: asyncio.Event, logger: logging.Logger):
    """
    Maintain an authenticated WebSocket connection to Mattermost.
    Every INTERVAL_SEC seconds (±jitter), send a user_typing action — the same
    event the native client emits and the only activity signal used here.
    """
    ws_scheme = "wss" if MM_URL.startswith("https") else "ws"
    host      = MM_URL.split("://", 1)[1]
    ws_url    = f"{ws_scheme}://{host}/api/v4/websocket"

    seq = 1  # monotonically increasing message sequence counter

    while not stop_event.is_set():
        try:
            logger.info("Connecting to WebSocket: %s", ws_url)
            async with websockets.connect(ws_url, ping_interval=30, ping_timeout=10) as ws:
                # --- Authenticate ---
                auth_msg = json.dumps({
                    "seq": seq,
                    "action": "authentication_challenge",
                    "data": {"token": MM_TOKEN},
                })
                seq += 1
                await ws.send(auth_msg)

                # Wait for the OK response (or hello event)
                raw = await asyncio.wait_for(ws.recv(), timeout=15)
                resp = json.loads(raw)
                if resp.get("status") != "OK" and resp.get("event") != "hello":
                    logger.warning("Unexpected auth response: %s", resp)
                else:
                    logger.info("WebSocket authenticated ✓")

                # Drain any pending hello/status events
                try:
                    while True:
                        raw2 = await asyncio.wait_for(ws.recv(), timeout=2)
                        logger.debug("Received: %s", raw2[:120])
                except asyncio.TimeoutError:
                    pass

                # --- Main ping loop ---
                while not stop_event.is_set():
                    # 1. Send typing event over WebSocket
                    typing_msg = json.dumps({
                        "action": "user_typing",
                        "seq": seq,
                        "data": {"channel_id": channel_id, "parent_id": ""},
                    })
                    seq += 1
                    await ws.send(typing_msg)

                    # 2. Sleep until next ping with randomised jitter
                    jitter_range = INTERVAL_SEC * JITTER_PCT / 100
                    delay = max(30, INTERVAL_SEC + random.uniform(-jitter_range, jitter_range))
                    logger.info("WebSocket user_typing sent (seq=%d, channel=%s) — next in %ds",
                                seq - 1, channel_id, int(delay))

                    for _ in range(int(delay)):
                        if stop_event.is_set():
                            break
                        await asyncio.sleep(1)

        except asyncio.CancelledError:
            break
        except Exception as e:
            if stop_event.is_set():
                break
            logger.warning("WebSocket error: %s — reconnecting in 30 s", e)
            # Wait before retry, but honour stop_event
            for _ in range(30):
                if stop_event.is_set():
                    break
                await asyncio.sleep(1)

    logger.info("WebSocket loop exiting.")

# ---------------------------------------------------------------------------
# Validation & entry point
# ---------------------------------------------------------------------------

def validate_config(logger: logging.Logger) -> tuple[str, str] | None:
    """Validate config and return (username, channel_id), or None on failure."""
    missing = [k for k, v in [("MM_URL", MM_URL), ("MM_TOKEN", MM_TOKEN)] if not v]
    if missing:
        logger.error("Missing required config: %s. Set them in .env or as environment variables.", ", ".join(missing))
        return None

    me = get_me(logger)
    if not me:
        logger.error("Could not authenticate with Mattermost. Check MM_URL and MM_TOKEN.")
        return None
    logger.info("Authenticated as %s (%s)", me.get("username"), me["id"])

    channel_id = MM_CHANNEL or get_first_channel(logger)
    if not channel_id:
        logger.error("No channel ID found. Set MM_CHANNEL_ID in .env.")
        return None

    return me.get("username"), channel_id


def main():
    logger = setup_logging()
    logger.info("=" * 60)
    logger.info("Mattermost WebSocket Yapper starting")
    logger.info("Interval: %d s (±%d%% jitter) | Log: %s", INTERVAL_SEC, JITTER_PCT, LOG_FILE)

    result = validate_config(logger)
    if not result:
        sys.exit(1)
    _username, channel_id = result

    stop_event = asyncio.Event()

    def _handle_signal(sig, frame):
        logger.info("Signal %s received — stopping.", sig)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    asyncio.run(websocket_loop(channel_id, stop_event, logger))
    logger.info("Yapper stopped.")


if __name__ == "__main__":
    main()
