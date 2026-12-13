# Ordera

React 19 and FastAPI restaurant voice assistant. The source archive was imported into local Git, with the original repository configured as origin. The local history starts at the archive snapshot.

## Run locally

On this Mac, double-click Start.command or run `./Start.command` from this directory. Open http://127.0.0.1:8080 in Chrome. Stop the server with Control-C. The launcher uses the local Python environment when available. On a fresh machine use Python 3.11 with pip and internet access for the first install.

For a manual setup on macOS or Linux run these commands from the project directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r voice_agents_backend/requirements.txt
.venv/bin/python voice_agents_backend/main.py
```

Select **Try with a demo token**. The original authentication stub accepts any nonblank token. Keep this app on localhost and never enter your Deepgram key in the sign-in form. Orders are simulated, shared in memory and reset on restart. Table searches only show availability.

## Modes

* Without a key, try “Show the menu”, “Table for 2”, “Order tiramisu for table 4” and “Status ORD-0001”. The demo matches simple phrases and uses browser speech synthesis. Speak uses browser speech recognition where supported, which may send audio to your browser provider and require internet. Typed messages work without speech services.
* For live voice, copy `voice_agents_backend/.env.example` to `voice_agents_backend/.env`, enter DEEPGRAM_API_KEY and restart. Select **Start voice session** and grant microphone access. The server sends audio and messages to Deepgram. Usage may incur charges. Mute pauses microphone input, and End session releases the microphone. Live mode requires internet and an enabled Voice Agent account.
* Record screen captures the selected screen or tab and any audio shared through the browser picker. Microphone audio is not mixed in separately. Download recordings before refreshing or signing out.

## Development

FastAPI serves voice_agents_frontend/public directly. The React 19.2.7 runtime in react.js was taken from the cached Playwright dashboard bundle (React, React DOM and Scheduler only, MIT license in LICENSE.txt). To regenerate from npm packages run `npm install && npm run build` inside voice_agents_frontend. No Node installation is needed to run the app.

Run the following tests with Python dependencies installed and Node 22 or newer.

```sh
.venv/bin/python -m pip install httpx
(cd voice_agents_backend && ../.venv/bin/python -m unittest -v)
node --test voice_agents_frontend/test.mjs
```

The WebSocket test substitutes a fake upstream agent. For a live check, ask for desserts, interrupt playback, mute and send a typed message, then end the session and check that the browser releases the microphone.
