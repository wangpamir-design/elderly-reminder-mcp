import os
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

DB_PATH = "reminders.db"


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                repeat TEXT NOT NULL,
                notes TEXT,
                completed INTEGER DEFAULT 0,
                notified INTEGER DEFAULT 0
            )
            """
        )


init_db()
mcp = MCPServer("ElderlyReminders")


@mcp.tool()
def add_reminder(
    user_id: str,
    title: str,
    remind_at_iso: str,
    repeat: str = "none",
    notes: Optional[str] = None,
) -> dict:
    """Create a reminder for an older adult."""
    parsed_time = datetime.fromisoformat(remind_at_iso)
    reminder_id = str(uuid.uuid4())[:8]
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO reminders (id, user_id, title, remind_at, repeat, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (reminder_id, user_id, title, parsed_time.isoformat(), repeat, notes or ""),
        )
    return {
        "status": "created",
        "reminder": {
            "id": reminder_id,
            "user_id": user_id,
            "title": title,
            "remind_at": parsed_time.isoformat(),
            "repeat": repeat,
            "notes": notes or "",
        },
    }


@mcp.tool()
def list_reminders(user_id: str, include_completed: bool = False) -> list[dict]:
    """List upcoming reminders for a user."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        query = "SELECT * FROM reminders WHERE user_id = ?"
        if not include_completed:
            query += " AND completed = 0"
        rows = conn.execute(query, (user_id,)).fetchall()
        return [dict(r) for r in rows]


@mcp.tool()
def complete_reminder(user_id: str, reminder_id: str) -> dict:
    """Mark a reminder as done."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "UPDATE reminders SET completed = 1 WHERE user_id = ? AND id = ?",
            (user_id, reminder_id),
        )
        if cur.rowcount == 0:
            return {"status": "not_found", "reminder_id": reminder_id}
    return {"status": "completed", "reminder_id": reminder_id}


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


security = TransportSecuritySettings(
    enable_dns_rebinding_protection=False,
    allowed_hosts=[
        "elderly-reminder-mcp.onrender.com",
        "elderly-reminder-mcp.onrender.com:*",
        "localhost",
        "127.0.0.1",
    ],
)

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=False,
    json_response=True,
    transport_security=security,
)

app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health():
    return {"status": "ok"}


@app.get("/due-reminders")
def get_due_reminders(user_id: str = "default_user"):
    """Return reminders whose scheduled time has arrived and mark them as notified."""
    now_iso = datetime.now().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        due = conn.execute(
            """
            SELECT * FROM reminders
            WHERE user_id = ? AND completed = 0 AND notified = 0 AND remind_at <= ?
            """,
            (user_id, now_iso),
        ).fetchall()
        due_list = [dict(r) for r in due]
        for r in due_list:
            conn.execute("UPDATE reminders SET notified = 1 WHERE id = ?", (r["id"],))
    return {"due": due_list}


app.mount("/", mcp_app)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
