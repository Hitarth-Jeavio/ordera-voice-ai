# Ordera

React 19 and FastAPI restaurant voice assistant. The source archive was imported into local Git, with the original repository configured as origin. The local history starts at the archive snapshot.

## Run locally

On any OS run `python start.py` from this directory (use `py start.py` on Windows). It creates `.venv`, installs dependencies on first run and starts the server. Double-click Start.command on macOS or Start.bat on Windows for the same result. Open http://127.0.0.1:8080 in Chrome. Stop the server with Control-C. On a fresh machine use Python 3.11 or newer with pip and internet access for the first install.

For a manual setup on macOS or Linux (on Windows use `.venv\Scripts\python.exe`) run these commands from the project directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r voice_agents_backend/requirements.txt
.venv/bin/python voice_agents_backend/main.py
```

Select **Try with a demo token**. The original authentication stub accepts any nonblank token. Keep this app on localhost and never enter your Deepgram key in the sign-in form. Simulated orders persist across restarts. Each token maps to a guest via its SHA-256 digest. Everyone using the demo token shares the same guest and order history. This is demo authentication only. See the [14 tool commands](voice_agents_backend/README.md#restaurant-tools) for bookings, changes, history and bills.

## SQLite viewer

Open [View SQLite](http://127.0.0.1:8080/database) from the header while the server is running. Use [the menu link](http://127.0.0.1:8080/database#menu_items) to jump directly to menu items. This read-only development viewer exposes all local guests’ conversations and orders to anyone with access to the local browser. Keep it on localhost and do not proxy it publicly. Password hashes and token digests are omitted.

## Local data

Startup creates voice_agents_backend/voice_agent.db and seeds six fictional Ahmedabad restaurants with 72 dishes and 70 dining tables. Set VOICE_DB_PATH to an absolute path to use another SQLite file. Back up the file before changing the schema. Database files and SQLite sidecars are ignored by Git.

Typed demo exchanges and live ConversationText events are stored locally in plaintext until deleted. Each demo request is a separate session. A live session spans one browser WebSocket connection. Audio is not stored in SQLite. Avoid sending sensitive information. See [database details](voice_agents_backend/README.md).

## Modes

* Without a key, select **Use scripted demo** and try “Show the menu”, “Table for 2”, “Order tiramisu for table 4” and “Status ORD-0001”. The demo matches simple phrases and uses browser speech synthesis. Speak uses browser speech recognition where supported, which may send audio to your browser provider and require internet. Typed messages work without speech services.
* For live voice, copy `voice_agents_backend/.env.example` to `voice_agents_backend/.env`, enter DEEPGRAM_API_KEY and restart. Select **Start voice session** and grant microphone access. The server sends audio and messages to Deepgram. Usage may incur charges. Mute pauses microphone input, and End session releases the microphone. Live mode requires internet and an enabled Voice Agent account.
* Record screen captures the selected screen or tab and any audio shared through the browser picker. Microphone audio is not mixed in separately. Download recordings before refreshing or signing out.

## Development

FastAPI serves voice_agents_frontend/public directly. The React 19.2.7 runtime in react.js was taken from the cached Playwright dashboard bundle (React, React DOM and Scheduler only, MIT license in LICENSE.txt). To regenerate from npm packages run `npm install && npm run build` inside voice_agents_frontend. No Node installation is needed to run the app.

Run the following tests with Python dependencies installed and Node 22 or newer.

```sh
(cd voice_agents_backend && ../.venv/bin/python -m unittest -v)
node --test voice_agents_frontend/test.mjs
```

The WebSocket test substitutes a fake upstream agent. For a live check, ask for desserts, interrupt playback, mute and send a typed message, then end the session and check that the browser releases the microphone.
