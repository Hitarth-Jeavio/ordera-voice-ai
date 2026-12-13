# Ordera — Frontend

Flutter mobile app for real-time voice conversation with a Deepgram-powered AI agent. Streams microphone audio to the backend over WebSocket and plays back TTS audio as it arrives.

See [README.md](../README.md) for the full system design and flow diagrams.

---

## Prerequisites

- Flutter SDK 3.x
- Android or iOS device / emulator
- Backend running and accessible (local or via ngrok)

---

## Setup

Copy the example env file and set your backend URL:

```bash
cp .env.example .env
```

```env
BASE_URL=https://your-ngrok-or-server-url
```

---

## Run

```bash
flutter pub get
flutter run
```

On first launch the auth screen prompts for the **Server URL** and an **Access Token**. These are saved locally — subsequent launches skip straight to the voice screen.

---

## Features

| Feature | Description |
|---------|-------------|
| Voice streaming | PCM16 mic audio streamed at 16 kHz with echo cancellation |
| TTS playback | Agent audio played chunk-by-chunk as it arrives (24 kHz) |
| Barge-in | User can interrupt the agent mid-speech via amplitude gate or Deepgram VAD |
| Text input | Type messages directly alongside voice |
| Screen recording | Record screen + mic audio for demos; manage saved recordings in-app |
| Auto-reconnect | Reconnects automatically if the backend WebSocket drops |
