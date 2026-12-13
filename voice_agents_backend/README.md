# Ordera — Backend

FastAPI backend that bridges a Flutter client to [Deepgram's Voice Agent API](https://developers.deepgram.com/docs/voice-agent). It handles token authentication, relays real-time audio over WebSocket, and dispatches restaurant tool calls.

See [README.md](../README.md) for the full system design and flow diagrams.

---

## Prerequisites

- Python 3.10+
- Deepgram API key

---

## Setup

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Copy the example env file and fill in your key:

```bash
cp .env.example .env
```

```env
DEEPGRAM_API_KEY=...
```

---

## Run

```bash
uvicorn main:app --host 0.0.0.0 --port 8080
```

Expose for mobile device testing:

```bash
ngrok http 8080
```

---

## API

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/auth` | Validate access token |
| `GET` | `/health` | Health check |
| `WS` | `/ws?token=` | Real-time voice bridge |

## Agent Functions

| Function | Description |
|----------|-------------|
| `get_menu` | Return menu items for a category (appetizers, mains, desserts, all) |
| `check_table_availability` | Return available reservation times for a date and party size |
| `place_order` | Place a food order for a table |
| `get_order_status` | Return the current status of an order |
