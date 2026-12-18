"""FastAPI backend: token auth + WebSocket bridge to Deepgram Voice Agent."""

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager

import websockets
from websockets.asyncio.client import ClientConnection
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from demo import reply
from viewer import router as viewer_router
import database as db
from pydantic import BaseModel, Field

from restaurant_functions import FUNCTION_MAP

# Uvicorn's reload worker can start from the project root.
load_dotenv(Path(__file__).resolve().with_name(".env"))


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

class AuthRequest(BaseModel):
    access_token: str


class AuthResponse(BaseModel):
    access_token: str
    user_id: str


def validate_token(token: str) -> bool:
    """Accept any non-empty token. Replace with real auth logic as needed."""
    return bool(token and token.strip())


# ---------------------------------------------------------------------------
# Deepgram bridge
# ---------------------------------------------------------------------------

def get_deepgram_api_key() -> str:
    key = os.getenv("DEEPGRAM_API_KEY")
    if not key:
        raise ValueError("DEEPGRAM_API_KEY not set in environment")
    return key


def load_config() -> dict:
    path = os.path.join(os.path.dirname(__file__), "config.json")
    with open(path, "r") as f:
        return json.load(f)


MAX_REPLAYED_MESSAGES = 30


async def execute_function_call(func_name: str, arguments: dict):
    """Dispatch a Deepgram function-call to the local FUNCTION_MAP (sync or async)."""
    if func_name in FUNCTION_MAP:
        result = await asyncio.to_thread(FUNCTION_MAP[func_name], **arguments)
        if asyncio.iscoroutine(result):
            result = await result
        return result
    return {"error": f"Unknown function: {func_name}"}


def create_function_call_response(func_id: str, func_name: str, result) -> dict:
    return {
        "type": "FunctionCallResponse",
        "id": func_id,
        "name": func_name,
        "content": json.dumps(result),
    }


def _ms(start: float) -> int:
    return round((time.monotonic() - start) * 1000)


async def handle_function_call_request(decoded: dict, sts_ws: ClientConnection):
    """Execute each function in a FunctionCallRequest and send results back to Deepgram."""
    for function_call in decoded.get("functions", []):
        func_id = function_call.get("id", "unknown")
        func_name = function_call.get("name", "unknown")
        try:
            arguments = json.loads(function_call.get("arguments", "{}"))
            started = time.monotonic()
            result = await execute_function_call(func_name, arguments)
            print(f"[LAT] tool {func_name} took {_ms(started)} ms")
            msg = create_function_call_response(func_id, func_name, result)
            await sts_ws.send(json.dumps(msg))
        except Exception as e:
            err = create_function_call_response(func_id, func_name, {"error": str(e)})
            await sts_ws.send(json.dumps(err))


async def store_transcripts(session_id: int, messages: asyncio.Queue):
    """Persist in arrival order without delaying the next audio frame."""
    while (entry := await messages.get()) is not None:
        try:
            await asyncio.to_thread(db.log_message, session_id, *entry)
        except Exception as exc:
            print(f"[DB] Could not save transcript: {type(exc).__name__}")


async def deepgram_receiver(sts_ws: ClientConnection, client_ws: WebSocket, messages: asyncio.Queue,
                            history: list | None = None):
    """Forward all Deepgram messages (JSON events + binary TTS audio) to the client."""
    tool_tasks: set[asyncio.Task] = set()
    user_done = None  # when the guest's last turn was transcribed, to time the first audio back
    try:
        async for message in sts_ws:
            if isinstance(message, str):
                decoded = json.loads(message)
                msg_type = decoded.get("type")
                print(f"[DG→Client] {msg_type}")
                try:
                    await client_ws.send_json(decoded)
                except Exception as e:
                    print(f"[DG→Client] Error forwarding JSON to client: {e}")
                    return
                if msg_type == "ConversationText":
                    role, content = decoded.get("role"), decoded.get("content")
                    messages.put_nowait((role, content))
                    if history is not None and role in ("user", "assistant") and content:
                        history.append({"type": "History", "role": role, "content": content})
                    if role == "user":
                        user_done = time.monotonic()
                if msg_type == "AgentStartedSpeaking":
                    print("[LAT] agent latency (s) from Deepgram: "
                          + ", ".join(f"{k}={decoded[k]}" for k in ("total_latency", "tts_latency", "ttt_latency") if k in decoded))
                if msg_type == "FunctionCallRequest":
                    # Run tools in the background so audio/events keep flowing meanwhile.
                    task = asyncio.create_task(handle_function_call_request(decoded, sts_ws))
                    tool_tasks.add(task)
                    task.add_done_callback(tool_tasks.discard)
            else:
                if user_done is not None:
                    print(f"[LAT] guest finished -> first agent audio: {_ms(user_done)} ms")
                    user_done = None
                try:
                    await client_ws.send_bytes(message)
                except Exception as e:
                    print(f"[DG→Client] Error forwarding audio to client: {e}")
                    return
    except websockets.exceptions.ConnectionClosed as e:
        print(f"[DG] Deepgram connection closed: {e}")
    except Exception as e:
        print(f"[DG] Unexpected error in deepgram_receiver: {e}")
    finally:
        for task in tool_tasks:
            task.cancel()


async def client_receiver(
    client_ws: WebSocket,
    sts_ws_ref: list,  # sts_ws_ref[0] is swapped on each Deepgram reconnect
    audio_queue: asyncio.Queue,
):
    """Receive client input (audio bytes or InjectUserMessage text) for the full session."""
    try:
        while True:
            data = await client_ws.receive()
            if data.get("type") == "websocket.disconnect":
                print("[Client] Client WebSocket disconnected")
                return
            if "text" in data:
                try:
                    msg = json.loads(data["text"])
                    if msg.get("type") == "InjectUserMessage":
                        ws = sts_ws_ref[0]
                        if ws:
                            await ws.send(json.dumps(msg))
                except (json.JSONDecodeError, websockets.exceptions.ConnectionClosed):
                    pass
            elif "bytes" in data:
                await audio_queue.put(data["bytes"])
    except WebSocketDisconnect:
        print("[Client] Client disconnected (WebSocketDisconnect)")
    except Exception as e:
        print(f"[Client] Unexpected error in client_receiver: {e}")


async def deepgram_sender(sts_ws: ClientConnection, audio_queue: asyncio.Queue):
    """Drain the audio queue and stream chunks to Deepgram."""
    try:
        while True:
            chunk = await audio_queue.get()
            await sts_ws.send(chunk)
    except (websockets.exceptions.ConnectionClosed, RuntimeError):
        pass


async def deepgram_keepalive(sts_ws: ClientConnection, interval: float = 6.0):
    """Send KeepAlive every 6 s — Deepgram disconnects after 8 s of silence."""
    try:
        while True:
            await asyncio.sleep(interval)
            await sts_ws.send(json.dumps({"type": "KeepAlive"}))
    except (websockets.exceptions.ConnectionClosed, RuntimeError, asyncio.CancelledError):
        pass


async def _cancel(task: asyncio.Task):
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def websocket_handler(websocket: WebSocket):
    """
    Main WebSocket handler.

    Keeps the client connection alive across Deepgram reconnects:
    if Deepgram closes the session, reconnect automatically while the
    client WebSocket stays open.
    """
    await websocket.accept()
    token = websocket.query_params.get("token") or websocket.headers.get("Authorization", "").replace("Bearer ", "")
    if not validate_token(token):
        await websocket.close(code=4001, reason="Invalid or missing token")
        return

    if not os.getenv("DEEPGRAM_API_KEY"):
        await websocket.close(code=4003, reason="Deepgram is not configured")
        return
    api_key = get_deepgram_api_key()
    config = load_config()
    base_prompt = config["agent"]["think"]["prompt"]
    db.current_user.set(await asyncio.to_thread(db.identify, token))
    session_id = await asyncio.to_thread(db.start_session)
    db.current_session.set(session_id)
    messages = asyncio.Queue()
    writer = asyncio.create_task(store_transcripts(session_id, messages))
    audio_queue = asyncio.Queue()
    sts_ws_ref = [None]
    history: list[dict] = []  # conversation so far, replayed if Deepgram reconnects

    client_rec = asyncio.create_task(client_receiver(websocket, sts_ws_ref, audio_queue))

    dg_session = 0
    try:
        while True:
            dg_session += 1
            print(f"[WS] Connecting to Deepgram (session {dg_session})...")
            try:
                sts_ws = await websockets.connect(
                    "wss://agent.deepgram.com/v1/agent/converse",
                    subprotocols=["token", api_key],
                    close_timeout=2,
                )
            except Exception as e:
                print(f"[WS] Failed to connect to Deepgram: {e}")
                try:
                    await websocket.send_json({"type": "error", "message": str(e)})
                except Exception:
                    pass
                break

            print(f"[WS] Deepgram session {dg_session} connected, sending config")
            sts_ws_ref[0] = sts_ws
            active = await asyncio.to_thread(db.selected_restaurant)
            config["agent"]["think"]["prompt"] = (
                f"{base_prompt}\nCurrent restaurant at connection time: {active['name']} "
                f"(ID {active['id']}). A successful selection supersedes it."
            )
            if history:
                config["agent"]["context"] = {"messages": history[-MAX_REPLAYED_MESSAGES:]}
            await sts_ws.send(json.dumps(config))

            sender = asyncio.create_task(deepgram_sender(sts_ws, audio_queue))
            receiver = asyncio.create_task(deepgram_receiver(sts_ws, websocket, messages, history))
            keepalive = asyncio.create_task(deepgram_keepalive(sts_ws))

            done, pending = await asyncio.wait(
                [client_rec, receiver],
                return_when=asyncio.FIRST_COMPLETED,
            )

            client_done = client_rec in done
            receiver_done = receiver in done
            print(f"[WS] asyncio.wait returned — client_done={client_done}, receiver_done={receiver_done}")

            for t in done:
                if t.exception():
                    print(f"[WS] Task exception: {t.exception()}")

            await _cancel(keepalive)
            await _cancel(receiver)
            await _cancel(sender)
            sts_ws_ref[0] = None
            try:
                await sts_ws.close()
            except Exception:
                pass

            # Drain stale audio so the next Deepgram session starts clean
            while not audio_queue.empty():
                try:
                    audio_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

            if client_done:
                print("[WS] Client disconnected — ending session")
                break
            # Deepgram closed while client is still connected — reconnect
            print(f"[WS] Deepgram session {dg_session} ended, reconnecting...")
    except Exception as e:
        print(f"[WS] Unhandled error in websocket_handler: {e}")
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        print("[WS] Cleaning up — closing client WebSocket")
        await _cancel(client_rec)
        messages.put_nowait(None)
        try:
            await websocket.close()
        except Exception:
            pass
        await writer
        await asyncio.to_thread(db.end_session, session_id)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize()
    yield


app = FastAPI(title="Ordera API", lifespan=lifespan)
app.include_router(viewer_router)


@app.post("/auth", response_model=AuthResponse)
def auth(req: AuthRequest):
    """Validate access token and return it for the frontend to persist."""
    if not validate_token(req.access_token):
        raise HTTPException(status_code=401, detail="Invalid access token")
    return AuthResponse(
        access_token=req.access_token.strip(),
        user_id=f"user_{db.identify(req.access_token)}",
    )


@app.get("/health")
def health():
    return {"status": "ok", "live": bool(os.getenv("DEEPGRAM_API_KEY"))}


@app.websocket("/ws")
async def ws_voice(websocket: WebSocket):
    """Voice 2 Voice: client streams PCM audio in, receives JSON events + binary TTS audio out."""
    await websocket_handler(websocket)


class DemoMessage(AuthRequest):
    content: str
    restaurant_id: int | None = Field(default=None, gt=0, lt=2**63)


@app.post("/demo")
def demo(req: DemoMessage):
    if not validate_token(req.access_token):
        raise HTTPException(status_code=401, detail="Invalid access token")
    db.current_user.set(db.identify(req.access_token))
    try:
        session_id = db.start_session(req.restaurant_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.current_session.set(session_id)
    try:
        db.log_message(session_id, "user", req.content)
        content = reply(req.content)
        db.log_message(session_id, "assistant", content)
        return {"content": content, "restaurant_id": db.selected_restaurant()["id"]}
    finally:
        db.end_session(session_id)


public = Path(__file__).resolve().parents[1] / "voice_agents_frontend" / "public"
app.mount("/", StaticFiles(directory=public, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8080)
