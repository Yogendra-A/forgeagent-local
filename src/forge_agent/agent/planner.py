import json
from typing import Any, Dict, List, Optional

import ollama
from pydantic import BaseModel, Field, ValidationError

from forge_agent.config.settings import settings
from forge_agent.policy.engine import policy_engine


class PlanStep(BaseModel):
    step_index: int
    action_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    description: str


class Plan(BaseModel):
    steps: List[PlanStep]


SYSTEM_PROMPT = """
You are the ForgeAgent Planner. Convert natural-language user commands into
a structured execution plan.
You must output a single JSON object matching this schema:
{
  "steps": [
    {
      "step_index": 1,
      "action_name": "<action>",
      "arguments": { ... },
      "description": "Short explanation of this step"
    }
  ]
}

Supported Actions:
1. "notepad_open": {}
2. "notepad_write": {"text": "Note content to write"}
3. "notepad_save": {"filename": "note.txt"}
4. "explorer_create_folder": {"folder_name": "subfolder"}
5. "browser_search": {"query": "Search query"}

Guidelines:
- All actions must be inside the approved workspace directory. Do not write
  full system paths. Filenames must be simple base names.
- Do not attempt to run arbitrary terminal command scripts.
- Output JSON ONLY. Do not include markdown formatting or extra text.
"""


class Planner:
    def __init__(
        self, ollama_host: str = settings.ollama_host, model: str = settings.ollama_planner_model
    ):
        self.host = ollama_host
        self.model = model
        try:
            self.client: Optional[ollama.Client] = ollama.Client(host=self.host)
        except Exception:
            self.client = None

    def plan(self, prompt: str) -> Plan:
        """Call Ollama to plan the task, then validate outcomes against the policy schema."""
        plan_json = None
        if self.client:
            try:
                response = self.client.chat(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": f"Create a plan to: {prompt}"},
                    ],
                )
                content = response["message"]["content"].strip()
                # Clean up any potential markdown wrap
                if content.startswith("```json"):
                    content = content[7:]
                if content.endswith("```"):
                    content = content[:-3]
                content = content.strip()
                plan_json = json.loads(content)
            except Exception as e:
                print(
                    f"Warning: Planner Ollama chat failed: {e}. Falling back to rule-based planner."
                )

        # Fallback to rule-based planning if Ollama fails or is not running (e.g. during tests)
        if not plan_json:
            plan_json = self._generate_rule_based_plan(prompt)

        # 1. Validate structure using Pydantic
        try:
            plan = Plan.model_validate(plan_json)
        except ValidationError as val_err:
            raise ValueError(f"Planner output did not match expected structure: {val_err}")

        # 2. Strict policy validation of steps
        for step in plan.steps:
            self._validate_step_policy(step)

        return plan

    def _validate_step_policy(self, step: PlanStep) -> None:
        # Prevent invented commands
        valid_actions = {
            "notepad_open",
            "notepad_write",
            "notepad_save",
            "explorer_create_folder",
            "browser_search",
        }
        if step.action_name not in valid_actions:
            raise PermissionError(
                f"Action '{step.action_name}' is not supported by the tool registry."
            )

        # Check paths in arguments
        filename = step.arguments.get("filename")
        if filename:
            if not policy_engine.is_safe_path(str(settings.workspace_dir / filename)):
                raise PermissionError(
                    f"Filename '{filename}' escapes the approved workspace directory."
                )

        folder_name = step.arguments.get("folder_name")
        if folder_name:
            if not policy_engine.is_safe_path(str(settings.workspace_dir / folder_name)):
                raise PermissionError(
                    f"Folder name '{folder_name}' escapes the approved workspace directory."
                )

    def _generate_rule_based_plan(self, prompt: str) -> Dict[str, Any]:
        """Generate static plans for common commands (used for local testing / offline)."""
        p_lower = prompt.lower()
        steps = []

        # Notepad flow
        if "notepad" in p_lower or "note" in p_lower:
            steps.append(
                {
                    "step_index": 1,
                    "action_name": "notepad_open",
                    "arguments": {},
                    "description": "Launch Notepad native window",
                }
            )

            text_val = "Hello world from ForgeAgent"
            if "write" in p_lower or "say" in p_lower:
                # Basic parser logic
                parts = p_lower.split("write")
                if len(parts) > 1:
                    text_val = (
                        parts[1]
                        .split("then save")[0]
                        .split("and save")[0]
                        .split("save")[0]
                        .split("to")[0]
                        .strip()
                        .strip('"')
                        .strip("'")
                    )

            steps.append(
                {
                    "step_index": 2,
                    "action_name": "notepad_write",
                    "arguments": {"text": text_val},
                    "description": "Write text into Notepad",
                }
            )

            filename = "note.txt"
            if "save as" in p_lower or "save to" in p_lower:
                parts = p_lower.split("save")
                if len(parts) > 1:
                    filename = (
                        parts[1].replace("as", "").replace("to", "").strip().strip('"').strip("'")
                    )

            steps.append(
                {
                    "step_index": 3,
                    "action_name": "notepad_save",
                    "arguments": {"filename": filename},
                    "description": f"Save text file as {filename}",
                }
            )

        # File explorer folder creation
        elif "folder" in p_lower or "directory" in p_lower:
            folder_name = "new_folder"
            if "create" in p_lower:
                parts = p_lower.split("folder")
                if len(parts) > 1:
                    folder_name = parts[1].strip().strip('"').strip("'")

            steps.append(
                {
                    "step_index": 1,
                    "action_name": "explorer_create_folder",
                    "arguments": {"folder_name": folder_name},
                    "description": f"Create directory {folder_name} inside approved workspace",
                }
            )

        # Browser Search
        elif "search" in p_lower or "find" in p_lower or "lookup" in p_lower:
            query = prompt
            if "search for" in p_lower:
                query = prompt.split("search for", 1)[1].strip()

            steps.append(
                {
                    "step_index": 1,
                    "action_name": "browser_search",
                    "arguments": {"query": query},
                    "description": f"Search the web for query '{query}'",
                }
            )
        else:
            # Simple default response
            steps.append(
                {
                    "step_index": 1,
                    "action_name": "browser_search",
                    "arguments": {"query": prompt},
                    "description": f"Search the web for query '{prompt}'",
                }
            )

        return {"steps": steps}
