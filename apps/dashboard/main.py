import secrets
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import (
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Response,
    status,
)
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from forge_agent.agent.executor import TaskExecutor
from forge_agent.config.settings import settings
from forge_agent.desktop.automation import desktop_automation
from forge_agent.memory.database import db

# Generate static dashboard auth token
SESSION_TOKEN = secrets.token_hex(16)
print("*" * 60)
print(f"FORGEAGENT STARTED LOCALHOST PORT: {settings.forge_port}")
print(f"DASHBOARD ACCESS TOKEN: {SESSION_TOKEN}")
print(f"Open: http://127.0.0.1:{settings.forge_port}/?token={SESSION_TOKEN}")
print("*" * 60)


app = FastAPI(title="ForgeAgent Dashboard", docs_url=None, redoc_url=None)


# Protect against cross-origin malicious tabs
# CORS is completely blocked by default (empty origins list). Host header is validated.
@app.middleware("http")
async def check_host_and_origin(request, call_next):
    # Host header check (localhost/127.0.0.1 only)
    host = request.headers.get("host", "")
    if host not in {f"127.0.0.1:{settings.forge_port}", f"localhost:{settings.forge_port}"}:
        return PlainTextResponse("Forbidden Host header value.", status_code=403)

    # Origin header check
    origin = request.headers.get("origin")
    if origin:
        if origin not in {
            f"http://127.0.0.1:{settings.forge_port}",
            f"http://localhost:{settings.forge_port}",
        }:
            return PlainTextResponse("Forbidden Cross-Origin access.", status_code=403)

    response = await call_next(request)
    return response


# Token Dependency
def verify_token(
    authorization: Optional[str] = Header(None), forge_session: Optional[str] = Cookie(None)
):
    if authorization != f"Bearer {SESSION_TOKEN}" and forge_session != SESSION_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing dashboard session token.",
        )
    return SESSION_TOKEN


@app.post("/api/session")
async def create_session(authorization: Optional[str] = Header(None)) -> Response:
    if authorization != f"Bearer {SESSION_TOKEN}":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid dashboard session token."
        )
    response = Response(status_code=204)
    response.set_cookie("forge_session", SESSION_TOKEN, httponly=True, samesite="strict")
    return response


class TaskCreate(BaseModel):
    prompt: str
    dry_run: bool = True


@app.post("/api/tasks", dependencies=[Depends(verify_token)])
async def create_task(data: TaskCreate, background_tasks: BackgroundTasks):
    task_id = f"task_{secrets.token_hex(4)}"
    db.create_task(task_id, data.prompt)

    # Initialize background run
    executor = TaskExecutor(dry_run=data.dry_run)

    # Run in background thread pool to prevent blocking asyncio loop and Playwright Sync API errors
    background_tasks.add_task(executor.run_next_step, task_id)
    return {"task_id": task_id, "result": "Started"}


@app.get("/api/tasks", dependencies=[Depends(verify_token)])
async def list_tasks():
    return db.get_all_tasks()


@app.get("/api/tasks/{task_id}", dependencies=[Depends(verify_token)])
async def get_task(task_id: str):
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    steps = db.get_steps(task_id)
    pending_approval = db.get_pending_approval(task_id)
    return {"task": task, "steps": steps, "pending_approval": pending_approval}


@app.post("/api/tasks/{task_id}/resume", dependencies=[Depends(verify_token)])
async def resume_task(task_id: str, background_tasks: BackgroundTasks):
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task["state"] in ("executing", "queued", "planned"):
        return {"result": "Task is already running."}

    executor = TaskExecutor()
    background_tasks.add_task(executor.run_next_step, task_id)
    return {"result": "Resumed"}


@app.post("/api/tasks/{task_id}/approve", dependencies=[Depends(verify_token)])
async def approve_step(task_id: str, step_index: int, background_tasks: BackgroundTasks):
    # Retrieve pending approval request
    pending = db.get_pending_approval(task_id)
    if not pending or pending["step_index"] != step_index:
        raise HTTPException(status_code=400, detail="No pending approval matching this step.")

    if not db.update_approval_status(task_id, step_index, "approved"):
        raise HTTPException(status_code=400, detail="Approval has expired or is no longer pending.")

    # Resume task automatically in background thread pool
    executor = TaskExecutor()
    background_tasks.add_task(executor.run_next_step, task_id)
    return {"status": "approved", "result": "Resumed"}


@app.post("/api/tasks/{task_id}/reject", dependencies=[Depends(verify_token)])
async def reject_step(task_id: str, step_index: int, background_tasks: BackgroundTasks):
    pending = db.get_pending_approval(task_id)
    if not pending or pending["step_index"] != step_index:
        raise HTTPException(status_code=400, detail="No pending approval matching this step.")

    if not db.update_approval_status(task_id, step_index, "rejected"):
        raise HTTPException(status_code=400, detail="Approval has expired or is no longer pending.")

    # Executor handles rejection transition on resume in background thread pool
    executor = TaskExecutor()
    background_tasks.add_task(executor.run_next_step, task_id)
    return {"status": "rejected", "result": "Resumed"}


@app.post("/api/tasks/{task_id}/cancel", dependencies=[Depends(verify_token)])
async def cancel_task(task_id: str):
    db.update_task_state(task_id, "cancelled")
    return {"status": "cancelled"}


@app.get("/api/screenshots/{filename}", dependencies=[Depends(verify_token)])
async def get_screenshot(filename: str):
    # Verify file is inside screenshots path to prevent directory traversal
    screenshot_dir = (settings.workspace_dir / "screenshots").resolve()
    target_file = (screenshot_dir / filename).resolve()

    if not target_file.is_relative_to(screenshot_dir):
        raise HTTPException(status_code=403, detail="Access denied.")
    if not target_file.exists():
        raise HTTPException(status_code=404, detail="Screenshot not found.")

    return FileResponse(str(target_file))


# Run emergency stop chord binding
def handle_emergency_takeover(reason: str):
    print(f"EMERGENCY CANCEL TRIGGERED: {reason}")
    # Cancel all currently active tasks
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE tasks SET state = 'cancelled' "
            "WHERE state IN ('queued', 'planned', 'awaiting_approval', 'executing')"
        )
        conn.commit()


# Start global listener
desktop_automation.start_takeover_listener(handle_emergency_takeover)


# Redirect root path to visual static dashboard
@app.get("/")
async def root_redirect(token: Optional[str] = None):
    url = "/static/index.html"
    if token:
        url += f"?token={token}"
    return RedirectResponse(url=url)


# Serve static dashboard files
static_dir = Path(__file__).resolve().parent / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=settings.forge_port)
