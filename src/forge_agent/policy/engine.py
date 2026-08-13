import time
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import urlparse

from forge_agent.config.settings import settings


class PolicyEngine:
    def __init__(self, workspace_dir: Path = settings.workspace_dir):
        self.workspace_dir = workspace_dir.resolve()

    def is_safe_path(self, path_str: str) -> bool:
        """Resolve path and verify that it does not escape the approved workspace folder."""
        try:
            target_path = Path(path_str)
            # Resolve to absolute path, resolving symlinks/junctions
            resolved_target = target_path.resolve()

            # If path does not exist, check safety of its nearest existing parent directory
            if not resolved_target.exists():
                parent = target_path.parent.resolve()
                return parent.as_posix().lower().startswith(self.workspace_dir.as_posix().lower())

            return (
                resolved_target.as_posix().lower().startswith(self.workspace_dir.as_posix().lower())
            )
        except Exception:
            return False

    def is_allowed_application(self, binary_name: str) -> bool:
        """Check if application binary name is allowlisted."""
        name = Path(binary_name).name.lower()
        return name in {app.lower() for app in settings.allowed_applications}

    def is_allowed_domain(self, url_str: str) -> bool:
        """Parse domain and verify against allowed list. Checks redirects/navigations."""
        try:
            parsed = urlparse(url_str)
            hostname = parsed.hostname
            if not hostname:
                return False
            hostname = hostname.lower()

            # Allow localhost bindings for internal operations
            if hostname in ("localhost", "127.0.0.1"):
                return True

            # Check suffix/matches
            for allowed in settings.allowed_domains:
                allowed = allowed.lower()
                if hostname == allowed or hostname.endswith("." + allowed):
                    return True
            return False
        except Exception:
            return False

    def is_approval_required(self, action_name: str, arguments: Dict[str, Any]) -> Tuple[bool, str]:
        """Check if action requires user confirmation and build descriptive summary."""
        # Check standard config policies
        if action_name in settings.require_approval_for:
            summary = f"Sensitive action '{action_name}' requested. Arguments: {arguments}"
            return True, summary

        # Check outbound data or coordinate clicking fallbacks
        if action_name == "click_coordinates":
            return (
                True,
                "Coordinate-based click fallback. Clicks are fragile; confirmation required.",
            )

        if action_name in ("upload_file", "clipboard_read", "form_submit", "send_external"):
            summary = f"Outbound data transmission: {action_name} | Arguments: {arguments}"
            return True, summary

        return False, ""

    def check_budget(self, action_count: int, start_time: float) -> Tuple[bool, str]:
        """Verify that current execution remains inside action budget and time limit."""
        if action_count >= settings.max_actions_per_task:
            return (
                False,
                f"Action count {action_count} exceeded budget of {settings.max_actions_per_task}.",
            )

        elapsed = time.time() - start_time
        if elapsed >= settings.timeout_seconds:
            return (
                False,
                f"Task timed out. Elapsed {elapsed:.1f}s exceeded budget of {settings.timeout_seconds}s.",
            )

        return True, ""


# Global policy engine instance
policy_engine = PolicyEngine()
