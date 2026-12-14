"""Local, read-only SQLite browser for the development server."""
from contextlib import closing
from pathlib import Path
import sqlite3

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

import database

router = APIRouter()
TABLES = ("restaurants", "restaurant_tables", "menu_items", "users", "orders",
          "order_items", "reservations", "sessions", "messages")
HIDDEN = {"password_hash", "token_digest"}


def require_local(request: Request):
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or request.url.hostname not in ("localhost", "127.0.0.1", "::1")):
        raise HTTPException(403, "Database viewer is only available on localhost.")


@router.get("/database", include_in_schema=False)
def database_page(request: Request):
    require_local(request)
    return FileResponse(database.ROOT.parent / "voice_agents_frontend/public/database.html",
                        headers={"X-Frame-Options": "DENY"})


@router.get("/api/database/{table}")
def browse(request: Request, table: str):
    require_local(request)
    if table not in TABLES:
        raise HTTPException(404, "Unknown table")
    uri = Path(database.database_path()).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.execute("BEGIN")
        counts = {name: con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                  for name in TABLES}
        columns = [row[1] for row in con.execute(f'PRAGMA table_info("{table}")')
                   if row[1] not in HIDDEN]
        projection = ", ".join(f'"{name}"' for name in columns)
        rows = con.execute(f'SELECT {projection} FROM "{table}" ORDER BY id').fetchall()
    return JSONResponse(dict(table=table, counts=counts, columns=columns, rows=rows),
                        headers={"Cache-Control": "no-store"})
