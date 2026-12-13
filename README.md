# Ordera — Architecture & Developer Guide

Real-time voice conversation system powered by Deepgram's Voice Agent API.
A Flutter mobile app streams microphone audio to a FastAPI backend, which bridges it to Deepgram and relays TTS audio back in real-time.

---

## 1. Bird's Eye View

```
┌─────────────────────────┐         ┌─────────────────────────┐         ┌─────────────────────────┐
│   User's Device (App)   │         │     FastAPI Backend      │         │  Deepgram Voice Agent   │
│                         │         │                          │         │                         │
│  • Microphone capture   │◄───────►│  • Token authentication  │◄───────►│  • Speech-to-text       │
│  • Speaker playback     │  secure │  • WebSocket bridge      │  audio  │  • LLM (GPT-4o-mini)    │
│  • Chat UI & history    │  link   │  • Auto-reconnect logic  │    +    │  • Text-to-speech       │
│  • Screen recording     │         │  • Function dispatching  │  events │                         │
└─────────────────────────┘         └────────────┬────────────┘         └─────────────────────────┘
                                                 │
                                                 │  Function (Tool) Calls
                                                 ▼
                                    ┌────────────────────────┐
                                    │     Restaurant Tools    │
                                    │  get_menu()            │
                                    │  check_availability()  │
                                    │  place_order()         │
                                    │  get_order_status()    │
                                    └────────────────────────┘
```

---

## 2. Request Flow

### 2.1 Authentication

```mermaid
sequenceDiagram
    participant App as Flutter App
    participant Backend as FastAPI Backend

    App->>Backend: POST /auth { access_token }
    Backend-->>App: 200 { access_token, user_id }
    Note over App: Store token + base URL, navigate to voice screen
```

### 2.2 Voice Session

```mermaid
sequenceDiagram
    participant App as Flutter App
    participant Backend as FastAPI Backend
    participant DG as Deepgram

    App->>Backend: WS connect /ws?token=...
    Backend->>DG: WS connect converse API
    Backend->>DG: Send config.json
    Note over Backend,DG: Tasks: sender, receiver, keepalive

    loop Each conversation turn
        App->>Backend: PCM16 audio 16kHz
        Backend->>DG: PCM16 audio

        DG-->>Backend: ConversationText (user transcript)
        Backend-->>App: ConversationText JSON

        DG-->>Backend: TTS audio 24kHz
        Backend-->>App: TTS audio bytes
        Note over App: Buffered and played chunk-by-chunk

        DG-->>Backend: ConversationText (agent reply)
        Backend-->>App: ConversationText JSON

        DG-->>Backend: AgentAudioDone
        Backend-->>App: AgentAudioDone JSON
        Note over App: flush remaining audio, then unmute mic
    end

    Note over App,Backend: Deepgram drops: backend reconnects,
    Note over App,Backend: client WS stays open
```

### 2.3 Function Calls

```mermaid
sequenceDiagram
    participant DG as Deepgram
    participant Backend as FastAPI Backend
    participant OAI as OpenAI GPT-4o-mini

    DG->>Backend: FunctionCallRequest { name, arguments }

    alt get_menu
        Note over Backend: Look up menu items by category
    else check_table_availability
        Note over Backend: Return available reservation times
    else place_order
        Note over Backend: Store order, return order ID
    else get_order_status
        Note over Backend: Look up order by ID
    end

    Backend->>DG: FunctionCallResponse { content }
```

---

## 3. Audio Pipeline

```
┌──────────────────────────────────────────────────────────────────────────┐
│                          Microphone → Deepgram                           │
│                                                                          │
│  Microphone                                                              │
│  PCM16 @ 16 kHz  ──►  echoCancel  ──►  noiseSuppress  ──►  /ws          │
│  (mono)               (AEC)            (NS)              WebSocket       │
│                                                             │            │
│                                                         FastAPI          │
│                                                             │            │
│                                                         Deepgram STT     │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│                          Deepgram → Speaker                              │
│                                                                          │
│  Deepgram TTS                                                            │
│  PCM16 @ 24 kHz  ──►  FastAPI  ──►  /ws  ──►  AudioPlaybackHelper       │
│                                   WebSocket        │                     │
│                                               buffer ~250 ms             │
│                                               PCM16 → WAV                │
│                                               play chunk-by-chunk        │
│                                                   │                      │
│                                                Speaker                   │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Barge-In

Two independent layers stop the agent from talking over itself:

```
┌─────────────────────────────────────────────────────────────────┐
│  Layer 1 — Amplitude Gate (mic side)                            │
│                                                                 │
│  While _agentAudioActive == true:                               │
│    peak(chunk) < 3000  →  drop  (likely speaker echo)           │
│    peak(chunk) >= 3000 →  forward + audioPlayback.clear()       │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  Layer 2 — Deepgram VAD                                         │
│                                                                 │
│  UserStartedSpeaking event  →  audioPlayback.clear()            │
└─────────────────────────────────────────────────────────────────┘

After AgentAudioDone:
  flush() plays remaining buffered audio, then clears _agentAudioActive
  (prevents the bot from hearing its own speaker output during flush)
```

---

## 5. Component Reference

### Backend (`voice_agents_backend/`)

| File | Responsibility |
|------|---------------|
| `main.py` | Auth endpoint, WebSocket bridge, auto-reconnect, keepalive |
| `restaurant_functions.py` | Function implementations dispatched on Deepgram tool calls |
| `config.json` | Deepgram agent config: STT model, LLM, TTS voice, function schemas |

**API Endpoints**

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/auth` | Validates token; returns it for client storage |
| `GET` | `/health` | Health check |
| `WS` | `/ws?token=` | Real-time voice bridge |

**Agent Functions**

| Function | Description |
|----------|-------------|
| `get_menu` | Return menu items for a category (appetizers, mains, desserts, all) |
| `check_table_availability` | Return available reservation times for a date and party size |
| `place_order` | Place a food order for a table |
| `get_order_status` | Return the current status of an order |

### Frontend (`voice_agents_frontend/`)

| File | Responsibility |
|------|---------------|
| `main.dart` | App entry point, splash route, stored-token check |
| `screens/auth_screen.dart` | Server URL + access token login form |
| `screens/voice_screen.dart` | Voice UI: mic streaming, chat bubbles, barge-in, screen recording |
| `services/voice_service.dart` | WebSocket client — splits messages into JSON events and binary audio |
| `services/audio_helper.dart` | PCM16 to WAV conversion, chunked playback, barge-in with cooldown |
| `services/storage_service.dart` | SharedPreferences wrapper for token and base URL |
| `services/screen_recording_service.dart` | Screen + microphone recording and file management |

---

## 6. Environment Variables

**Backend** (`voice_agents_backend/.env`)
```env
DEEPGRAM_API_KEY=...    # Deepgram Voice Agent API key
```

**Frontend** (`voice_agents_frontend/.env`)
```env
BASE_URL=...            # Backend URL (local or ngrok)
```

---

## 7. Running Locally

**Backend**
```bash
cd voice_agents_backend
cp .env.example .env    # fill in API keys
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

Expose for mobile device testing:
```bash
ngrok http 8080
```

**Frontend**
```bash
cd voice_agents_frontend
cp .env.example .env    # set BASE_URL to your backend URL
flutter pub get
flutter run
```
