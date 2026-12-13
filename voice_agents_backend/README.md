# Ordera API

See the [project guide](../README.md) for setup and testing. The server serves React at /, validates demo tokens at POST /auth and reports live mode at GET /health. POST /demo handles sample restaurant commands. The /ws bridge uses 16 kHz mono signed PCM16 input and 24 kHz mono signed PCM16 output with JSON control messages. Keep config.json and the frontend audio settings in sync.
