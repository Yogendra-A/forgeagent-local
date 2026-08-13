import hashlib
import json
import os
import time
from typing import Any, Optional

from PIL import ImageGrab

from forge_agent.agent.planner import Planner
from forge_agent.agent.verifier import verifier
from forge_agent.audit.logger import audit_logger
from forge_agent.browser.automation import browser_automation
from forge_agent.config.settings import settings
from forge_agent.desktop.automation import desktop_automation
from forge_agent.memory.database import db
from forge_agent.policy.engine import policy_engine


class TaskExecutor:
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.planner = Planner()
        self.screenshot_dir = settings.workspace_dir / "screenshots"
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)

    def capture_screenshot(self, filename: str) -> Optional[str]:
        """Capture full screen screenshot and save to local workspace directory."""
        path = self.screenshot_dir / filename
        try:
            # Native Windows screen capture using Pillow (ImageGrab)
            img = ImageGrab.grab()
            img.save(path)
            return str(path)
        except Exception as e:
            # Log warning and return empty path if in a headless/CI environment
            print(f"Warning: Failed to capture screen screenshot: {e}")
            return None

    def run_next_step(self, task_id: str) -> str:
        """Execute the next logical transition of the task state machine."""
        task = db.get_task(task_id)
        if not task:
            return f"Error: Task {task_id} not found."

        state = task["state"]
        if state in ("verified", "failed", "cancelled"):
            return f"Task is already completed with state: {state}"

        # 1. State: queued -> generate plan and transition to planned
        if state == "queued":
            db.update_task_state(task_id, "planned")
            audit_logger.log_action(task_id, "task_planning_started", {"prompt": task["prompt"]})
            try:
                plan = self.planner.plan(task["prompt"])
                for planned_step in plan.steps:
                    db.create_step(
                        task_id,
                        planned_step.step_index,
                        planned_step.action_name,
                        json_serialize(planned_step.arguments),
                        planned_step.description,
                    )

                if self.dry_run:
                    db.update_task_state(task_id, "verified")
                    audit_logger.log_action(
                        task_id, "dry_run_plan_completed", {"plan": plan.model_dump()}
                    )
                    return "Dry run plan generated and verified."

                # Check next step
                return self.run_next_step(task_id)
            except Exception as e:
                db.update_task_state(task_id, "failed")
                audit_logger.log_action(
                    task_id, "planning_failed", {"error": str(e)}, level="ERROR"
                )
                return f"Planning failed: {e}"

        # 2. State: planned or executing -> fetch next step
        steps = db.get_steps(task_id)
        pending_steps = [s for s in steps if s["status"] == "pending"]
        if not pending_steps:
            db.update_task_state(task_id, "verified")
            audit_logger.log_action(task_id, "task_completed", {})
            return "Task completed and verified."

        step = pending_steps[0]
        step_index = step["step_index"]
        action_name = step["action_name"]
        arguments = json_deserialize(step["arguments"])

        # Cancellation is checked immediately before every action. A dashboard or
        # hotkey cancellation must never allow a queued action to continue.
        latest_task = db.get_task(task_id)
        if latest_task is None or latest_task["state"] == "cancelled":
            return "Task cancelled before action execution."

        # 3. Enforce budget limits
        action_count = len([s for s in steps if s["status"] in ("verified", "executing")])
        budget_ok, budget_err = policy_engine.check_budget(action_count, task["created_at"])
        if not budget_ok:
            db.update_task_state(task_id, "failed")
            db.update_step(task_id, step_index, "failed", error=budget_err)
            audit_logger.log_action(
                task_id, "budget_exceeded", {"error": budget_err}, level="ERROR"
            )
            return f"Failed: {budget_err}"

        # 4. Check policy for sensitive approvals
        requires_approval, approval_summary = policy_engine.is_approval_required(
            action_name, arguments
        )
        if requires_approval:
            # Check existing approvals
            approval = db.get_latest_approval(task_id, step_index)
            if not approval:
                # Generate unique bindings
                args_hash = hashlib.sha256(step["arguments"].encode()).hexdigest()

                # Capture baseline pre-screenshot hash for state binding
                screenshot_file = f"pre_{task_id}_{step_index}.png"
                screenshot_path = self.capture_screenshot(screenshot_file)
                screenshot_hash = ""
                if screenshot_path and os.path.exists(screenshot_path):
                    with open(screenshot_path, "rb") as f:
                        screenshot_hash = hashlib.sha256(f.read()).hexdigest()

                db.create_approval_request(
                    task_id, step_index, action_name, args_hash, screenshot_hash
                )
                db.update_task_state(task_id, "awaiting_approval")

                # Record pre-screenshot in step path
                db.update_step(task_id, step_index, "pending", pre_screenshot_path=screenshot_path)

                audit_logger.log_action(
                    task_id,
                    "approval_requested",
                    {
                        "step_index": step_index,
                        "action_name": action_name,
                        "summary": approval_summary,
                    },
                )
                return f"Execution paused. Action '{action_name}' requires approval."
            else:
                # Check status of pending approval
                if approval["status"] == "pending":
                    # Verify expiry
                    now = time.time()
                    if approval["expires_at"] < now:
                        db.update_approval_status(task_id, step_index, "expired")
                        db.update_task_state(task_id, "failed")
                        db.update_step(
                            task_id, step_index, "failed", error="Approval request expired."
                        )
                        audit_logger.log_action(
                            task_id, "approval_expired", {"step_index": step_index}, level="WARNING"
                        )
                        return "Failed: Approval request expired."
                    return f"Execution paused. Awaiting approval for '{action_name}'."
                elif approval["status"] == "rejected":
                    db.update_task_state(task_id, "cancelled")
                    db.update_step(
                        task_id, step_index, "cancelled", error="User rejected approval request."
                    )
                    audit_logger.log_action(
                        task_id, "action_rejected", {"step_index": step_index}, level="WARNING"
                    )
                    return "Cancelled: User rejected approval request."
                elif approval["status"] == "approved":
                    current_hash = hashlib.sha256(step["arguments"].encode()).hexdigest()
                    if approval["arguments_hash"] != current_hash:
                        db.update_task_state(task_id, "failed")
                        db.update_step(
                            task_id, step_index, "failed", error="Approval binding mismatch."
                        )
                        return "Failed: approval does not match the requested action."
                    # Revalidate UI state binding using screenshot hash comparison
                    temp_screenshot = f"check_{task_id}_{step_index}.png"
                    temp_path = self.capture_screenshot(temp_screenshot)
                    current_screenshot_hash = ""
                    if temp_path and os.path.exists(temp_path):
                        with open(temp_path, "rb") as f:
                            current_screenshot_hash = hashlib.sha256(f.read()).hexdigest()
                        try:
                            os.remove(temp_path)
                        except Exception:
                            pass

                    stored_hash = approval["screenshot_hash"]
                    if stored_hash and stored_hash != current_screenshot_hash:
                        db.update_task_state(task_id, "failed")
                        db.update_step(
                            task_id, step_index, "failed", error="Approval UI state mismatch."
                        )
                        return "Failed: UI state has changed since approval was requested."

                    db.update_task_state(task_id, "executing")
                else:
                    db.update_task_state(task_id, "failed")
                    return f"Failed: approval has status '{approval['status']}'."

        # 5. Execute Action
        db.update_step(task_id, step_index, "executing")
        audit_logger.log_action(
            task_id,
            "step_execution_started",
            {"step_index": step_index, "action_name": action_name},
        )

        pre_path = step["pre_screenshot_path"] or self.capture_screenshot(
            f"pre_{task_id}_{step_index}.png"
        )
        if pre_path:
            db.update_step(task_id, step_index, "executing", pre_screenshot_path=pre_path)

        output = ""
        error = ""
        try:
            # Execute mapped tools
            if action_name == "notepad_open":
                output = desktop_automation.open_notepad()
            elif action_name == "notepad_write":
                output = desktop_automation.write_notepad(arguments.get("text", ""))
            elif action_name == "notepad_save":
                output = desktop_automation.save_notepad(arguments.get("filename", "note.txt"))
            elif action_name == "explorer_create_folder":
                output = desktop_automation.explorer_create_folder(
                    arguments.get("folder_name", "new_folder")
                )
            elif action_name == "browser_search":
                results = browser_automation.search(arguments.get("query", ""))
                output = json_serialize(results)
            else:
                raise ValueError(f"Unsupported action: {action_name}")
        except Exception as e:
            error = str(e)

        post_path = self.capture_screenshot(f"post_{task_id}_{step_index}.png")

        latest_task = db.get_task(task_id)
        if latest_task is None or latest_task["state"] == "cancelled":
            db.update_step(task_id, step_index, "cancelled", post_screenshot_path=post_path)
            return "Task cancelled during action execution."

        # 6. Verify Action Outcome
        if error:
            db.update_task_state(task_id, "failed")
            db.update_step(
                task_id, step_index, "failed", post_screenshot_path=post_path, error=error
            )
            audit_logger.log_action(
                task_id,
                "step_execution_failed",
                {"step_index": step_index, "error": error},
                level="ERROR",
            )
            return f"Failed execution: {error}"

        success, verification_msg = verifier.verify_action(action_name, arguments, output)
        if success:
            db.update_step(
                task_id, step_index, "verified", post_screenshot_path=post_path, output=output
            )
            db.update_task_state(task_id, "executing")
            audit_logger.log_action(
                task_id, "step_verified", {"step_index": step_index, "message": verification_msg}
            )
            # Recurse to run next step in sequence
            return self.run_next_step(task_id)
        else:
            db.update_task_state(task_id, "failed")
            db.update_step(
                task_id,
                step_index,
                "failed",
                post_screenshot_path=post_path,
                output=output,
                error=verification_msg,
            )
            audit_logger.log_action(
                task_id,
                "step_verification_failed",
                {"step_index": step_index, "error": verification_msg},
                level="ERROR",
            )
            return f"Failed verification: {verification_msg}"


def json_serialize(data: Any) -> str:
    return json.dumps(data)


def json_deserialize(data_str: str) -> Any:
    if not data_str:
        return {}
    try:
        return json.loads(data_str)
    except Exception:
        return {}
