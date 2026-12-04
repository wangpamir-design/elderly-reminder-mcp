import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional
import uvicorn
from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("ElderlyReminders")
REMINDERS: list[dict] = []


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
    item = {
        "id": str(uuid.uuid4())[:8],
        "user_id": user_id,
        "title": title,
        "remind_at": parsed_time.isoformat(),
        "repeat": repeat,
        "notes": notes or "",
        "completed": False,
    }
    REMINDERS.append(item)
    return {"status": "created", "reminder": item}


@mcp.tool()
def list_reminders(user_id: str, include_completed: bool = False) -> list[dict]:
    """List upcoming reminders for a user."""
    return [
        r for r in REMINDERS
        if r["user_id"] == user_id and (include_completed or not r["completed"])
    ]


@mcp.tool()
def complete_reminder(user_id: str, reminder_id: str) -> dict:
    """Mark a reminder as done."""
    for r in REMINDERS:
        if r["user_id"] == user_id and r["id"] == reminder_id:
            r["completed"] = True
            return {"status": "completed", "reminder": r}
    return {"status": "not_found", "reminder_id": reminder_id}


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
    streamable_http_path="/",
    stateless_http=True,
    json_response=True,
    transport_security=security,
)

app = FastAPI(lifespan=lifespan)
app.mount("/mcp", mcp_app)


@app.get("/")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
