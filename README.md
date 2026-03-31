# Mattermost WebSocket Yapper

Keeps your Mattermost account appearing **Online** by periodically sending a `user_typing` WebSocket event — the same signal the native client sends when you type — before the server's 5-minute inactivity timeout fires.

---

## How It Works

Mattermost marks you as **Away** after ~5 minutes of no client activity, and **Offline** when your connection drops. Yapper prevents this by:

1. **Maintaining an open, authenticated WebSocket connection** to `/api/v4/websocket`.
2. **Every ~4 minutes** (configurable, with ±25% random jitter), sending a `user_typing` action — the same signal your real Mattermost client sends when you type.

No REST status API calls are made. The `user_typing` WebSocket event is indistinguishable from real client activity and does not produce a server-side record of a manual status override.

---

## Requirements

- Python 3.8+
- A Mattermost [Personal Access Token](https://docs.mattermost.com/developer/personal-access-tokens.html)

---

## Setup

```bash
# 1. Clone / download the project
cd mattermost-yapper

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create your config
cp .env.example .env
# Edit .env and fill in MM_URL and MM_TOKEN
```

### Getting a Personal Access Token

1. Log into Mattermost
2. Click your **profile picture → Security → Personal Access Tokens**
3. Click **Create Token**, give it a name, copy the token
4. Paste it as `MM_TOKEN` in your `.env`

### Finding a Channel ID (optional)

Leave `MM_CHANNEL_ID` blank to auto-detect (uses your first DM channel, which is the least disruptive). To specify one:

- Open the channel in Mattermost
- Click the channel name → **View Info**
- Copy the **Channel ID** at the bottom

---

## Usage

`yapper.py` always runs in the foreground. Use the platform-specific wrapper scripts to manage it as a background process.

### Windows (PowerShell)

```powershell
.\yapper.ps1 start    # start in the background (no console window)
.\yapper.ps1 stop     # stop the background process
.\yapper.ps1 status   # check if running
.\yapper.ps1 run      # run in the foreground (debug mode)
```

Or run directly (foreground only):

```powershell
python yapper.py
```

### Linux

```bash
chmod +x yapper.sh
./yapper.sh start
./yapper.sh stop
./yapper.sh status
./yapper.sh run       # foreground/debug
```

#### Auto-start on login (systemd)

```bash
mkdir -p ~/.config/systemd/user
cp yapper.service ~/.config/systemd/user/
# Edit the ExecStart and WorkingDirectory paths inside the file
systemctl --user daemon-reload
systemctl --user enable --now yapper
# Check logs:
journalctl --user -u yapper -f
```

### macOS

```bash
chmod +x yapper.sh
./yapper.sh start
./yapper.sh stop
./yapper.sh status
```

#### Auto-start on login (launchd)

```bash
# Edit com.yapper.mattermost.plist — replace YOUR_USERNAME with your macOS username
cp com.yapper.mattermost.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.yapper.mattermost.plist
```

---

## Configuration Reference

All settings live in `.env` (or can be set as real environment variables):

| Variable        | Required | Default | Description                                              |
|-----------------|----------|---------|----------------------------------------------------------|
| `MM_URL`        | ✅        | —       | Mattermost server URL, e.g. `https://mm.example.com`    |
| `MM_TOKEN`      | ✅        | —       | Personal Access Token                                    |
| `MM_CHANNEL_ID` | ❌        | auto    | Channel to "type" in; auto-detects DM channel if blank  |
| `MM_INTERVAL`   | ❌        | `240`   | Seconds between pings (keep below server's 300 s limit) |
| `MM_JITTER_PCT` | ❌        | `25`    | ±% randomness on interval (e.g. 25 → 180–300 s range)   |

---

## Logs

Logs are written (with rotation) to `yapper.log` in the same directory as the script.

---

## Caveats

- Users in the chosen channel may briefly see **"is typing…"** every 4 minutes. Prefer a quiet or DM channel.
- The REST `PUT /api/v4/users/me/status` endpoint is intentionally **not used** — those calls are recorded by the server as manual overrides. The `user_typing` WebSocket event replicates native client behaviour exactly.
- `requests` is still used for initial auth validation and channel auto-detection (GET calls only).
- Make sure your Personal Access Token is enabled by your System Administrator (`ServiceSettings.EnableUserAccessTokens` must be `true`).
- Check your organization's acceptable-use policy before deploying.

---

## License

MIT
