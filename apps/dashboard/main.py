import os
import secrets
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Depends, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import uvicorn

from forge_agent.config.settings import settings
from forge_agent.memory.database import db
from forge_agent.agent.executor import TaskExecutor
from forge_agent.desktop.automation import desktop_automation

# Generate static dashboard auth token
SESSION_TOKEN = secrets.token_hex(16)
print("*" * 60)
print(f"FORGEAGENT STARTED LOCALHOST PORT: {settings.forge_port}")
print(f"DASHBOARD ACCESS TOKEN: {SESSION_TOKEN}")
print(f"Open: http://127.0.0.1:{settings.forge_port}/static/index.html?token={SESSION_TOKEN}")
print("*" * 60)

# Write session token locally for test access verification
token_file = settings.workspace_dir / "session_token.txt"
try:
    with open(token_file, "w") as f:
        f.write(SESSION_TOKEN)
except Exception:
    pass

app = FastAPI(title="ForgeAgent Dashboard", docs_url=None, redoc_url=None)

# Protect against cross-origin malicious tabs
# CORS is completely blocked by default (empty origins list). Host header is validated.
@app.middleware("http")
async def check_host_and_origin(request, call_next):
    # Host header check (localhost/127.0.0.1 only)
    host = request.headers.get("host", "")
    if not any(h in host for h in ("127.0.0.1", "localhost", f"localhost:{settings.forge_port}", f"127.0.0.1:{settings.forge_port}")):
        return FileResponse(status_code=403, content=b"Forbidden Host header value.")
        
    # Origin header check
    origin = request.headers.get("origin")
    if origin:
        if not any(h in origin for h in ("127.0.0.1", "localhost")):
            return FileResponse(status_code=403, content=b"Forbidden Cross-Origin access.")
            
    response = await call_next(request)
    return response

# Token Dependency
def verify_token(authorization: Optional[str] = Header(None)):
    if not authorization or authorization != f"Bearer {SESSION_TOKEN}":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing dashboard session token."
        )
    return SESSION_TOKEN

class TaskCreate(BaseModel):
    prompt: str
    dry_run: bool = False

@app.post("/api/tasks", dependencies=[Depends(verify_token)])
async def create_task(data: TaskCreate):
    task_id = f"task_{secrets.token_hex(4)}"
    task = db.create_task(task_id, data.prompt)
    
    # Initialize background run
    executor = TaskExecutor(dry_run=data.dry_run)
    
    # Run first step
    # We run it synchronously for simple local UI response, or in background
    # Standard local dashboard handles step execution iteratively
    result = executor.run_next_step(task_id)
    return {"task_id": task_id, "result": result}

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
async def resume_task(task_id: str):
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
        
    executor = TaskExecutor()
    result = executor.run_next_step(task_id)
    return {"result": result}

@app.post("/api/tasks/{task_id}/approve", dependencies=[Depends(verify_token)])
async def approve_step(task_id: str, step_index: int):
    # Retrieve pending approval request
    pending = db.get_pending_approval(task_id)
    if not pending or pending["step_index"] != step_index:
        raise HTTPException(status_code=400, detail="No pending approval matching this step.")
        
    db.update_approval_status(task_id, step_index, "approved")
    
    # Resume task automatically in background
    executor = TaskExecutor()
    result = executor.run_next_step(task_id)
    return {"status": "approved", "result": result}

@app.post("/api/tasks/{task_id}/reject", dependencies=[Depends(verify_token)])
async def reject_step(task_id: str, step_index: int):
    pending = db.get_pending_approval(task_id)
    if not pending or pending["step_index"] != step_index:
        raise HTTPException(status_code=400, detail="No pending approval matching this step.")
        
    db.update_approval_status(task_id, step_index, "rejected")
    
    # Executor handles rejection transition on resume
    executor = TaskExecutor()
    result = executor.run_next_step(task_id)
    return {"status": "rejected", "result": result}

@app.post("/api/tasks/{task_id}/cancel", dependencies=[Depends(verify_token)])
async def cancel_task(task_id: str):
    db.update_task_state(task_id, "cancelled")
    return {"status": "cancelled"}

@app.get("/api/screenshots/{filename}", dependencies=[Depends(verify_token)])
async def get_screenshot(filename: str):
    # Verify file is inside screenshots path to prevent directory traversal
    screenshot_dir = settings.workspace_dir / "screenshots"
    target_file = (screenshot_dir / filename).resolve()
    
    if not target_file.as_posix().lower().startswith(screenshot_dir.resolve().as_posix().lower()):
        raise HTTPException(status_code=403, detail="Access denied.")
    if not target_file.exists():
        raise HTTPException(status_code=404, detail="Screenshot not found.")
        
    return FileResponse(str(target_file))

# Run emergency stop chord binding
def handle_emergency_takeover(reason: str):
    print(f"EMERGENCY CANCEL TRIGGERED: {reason}")
    # Cancel all currently active tasks
    with db.get_connection() as conn:
        conn.execute("UPDATE tasks SET state = 'cancelled' WHERE state IN ('queued', 'planned', 'awaiting_approval', 'executing')")
        conn.commit()

# Start global listener
desktop_automation.start_takeover_listener(handle_emergency_takeover)

# Serve static dashboard files
static_dir = Path(__file__).resolve().parent / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=settings.forge_port)
