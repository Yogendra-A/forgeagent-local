import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict

from forge_agent.config.settings import settings

# Compile regular expressions to mask sensitive information
MASK_PATTERNS = [
    (
        re.compile(
            r'(?i)"([^"]*(?:key|api|token|secret|password|passwd|auth|cookie|session)[^"]*)"\s*:\s*"([^"]+)"'
        ),
        r'"\1":"[MASKED]"',
    ),
    (
        re.compile(
            r'(?i)([^=&\s]*(?:key|api|token|secret|password|passwd|auth|cookie|session)[^=&\s]*)\s*([=:])\s*["\']?([^\s&,"\']+)["\']?'
        ),
        r"\1\2[MASKED]",
    ),
]


def mask_sensitive_data(message: str) -> str:
    """Scan and replace keys, tokens, passwords, cookies, or secrets with [MASKED]."""
    for pattern, replacement in MASK_PATTERNS:
        message = pattern.sub(replacement, message)
    return message


class StructuredAuditLogger:
    def __init__(self, log_dir: Path = settings.workspace_dir / "logs"):
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "audit.jsonl"
        self._setup_logger()

    def _setup_logger(self) -> None:
        self.logger = logging.getLogger("ForgeAgentAudit")
        self.logger.setLevel(logging.INFO)

        # Avoid duplicate handlers if already configured
        if not self.logger.handlers:
            handler = logging.FileHandler(self.log_file, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            self.logger.addHandler(handler)

    def log_action(
        self, task_id: str, action: str, details: Dict[str, Any], level: str = "INFO"
    ) -> None:
        # Convert details to JSON string and mask sensitive items
        details_str = json.dumps(details, default=str)
        masked_details_str = mask_sensitive_data(details_str)
        masked_details = json.loads(masked_details_str)

        log_record = {
            "timestamp": time.time(),
            "level": level,
            "task_id": task_id,
            "action": action,
            "details": masked_details,
        }

        self.logger.info(json.dumps(log_record))

        # Also log to system stderr/stdout for development visibility
        print(f"[{level}] Task: {task_id} | Action: {action} | Details: {masked_details_str}")


# Global audit logger
audit_logger = StructuredAuditLogger()
