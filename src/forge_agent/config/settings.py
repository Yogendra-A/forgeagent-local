import os
from pathlib import Path
from typing import Set

import yaml
from pydantic import BaseModel, Field

# Determine paths relative to root directory
ROOT_DIR = Path(__file__).resolve().parents[3]


def load_env_file(env_path: Path) -> dict[str, str]:
    env_vars = {}
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip()
    return env_vars


# Load variables from root .env if it exists
local_env = load_env_file(ROOT_DIR / ".env")


class Settings(BaseModel):
    forge_port: int = Field(default=8000)
    ollama_host: str = Field(default="http://localhost:11434")
    ollama_planner_model: str = Field(default="llama3.2")
    ollama_vision_model: str = Field(default="llava")
    workspace_dir: Path = Field(default=ROOT_DIR / "workspace")
    encryption_key: str = Field(default="")
    security_config_path: Path = Field(default=ROOT_DIR / "configs" / "config.yaml")

    # Policy configuration fields loaded from YAML
    allowed_applications: Set[str] = Field(default_factory=set)
    allowed_domains: Set[str] = Field(default_factory=set)
    max_actions_per_task: int = Field(default=20)
    timeout_seconds: int = Field(default=300)
    require_approval_for: Set[str] = Field(default_factory=set)
    approval_timeout_seconds: int = Field(default=300)
    max_log_age_days: int = Field(default=7)
    max_screenshots_age_days: int = Field(default=7)

    @classmethod
    def load(cls) -> "Settings":
        # Resolve config from environment/env file
        port = int(os.environ.get("FORGE_PORT") or local_env.get("FORGE_PORT") or "8000")
        host = (
            os.environ.get("OLLAMA_HOST")
            or local_env.get("OLLAMA_HOST")
            or "http://localhost:11434"
        )
        planner_model = (
            os.environ.get("OLLAMA_PLANNER_MODEL")
            or local_env.get("OLLAMA_PLANNER_MODEL")
            or "llama3.2"
        )
        vision_model = (
            os.environ.get("OLLAMA_VISION_MODEL") or local_env.get("OLLAMA_VISION_MODEL") or "llava"
        )

        ws_str = (
            os.environ.get("WORKSPACE_DIR")
            or local_env.get("WORKSPACE_DIR")
            or str(ROOT_DIR / "workspace")
        )
        workspace = Path(ws_str).resolve()

        enc_key = os.environ.get("ENCRYPTION_KEY") or local_env.get("ENCRYPTION_KEY") or ""

        sec_path_str = (
            os.environ.get("SECURITY_CONFIG_PATH")
            or local_env.get("SECURITY_CONFIG_PATH")
            or "configs/config.yaml"
        )
        sec_path = ROOT_DIR / sec_path_str

        # Create settings object first
        settings = cls(
            forge_port=port,
            ollama_host=host,
            ollama_planner_model=planner_model,
            ollama_vision_model=vision_model,
            workspace_dir=workspace,
            encryption_key=enc_key,
            security_config_path=sec_path,
        )

        # Parse YAML configuration if available
        if sec_path.exists():
            try:
                with open(sec_path, "r", encoding="utf-8") as f:
                    config_data = yaml.safe_load(f) or {}

                settings.allowed_applications = set(config_data.get("allowed_applications") or [])
                settings.allowed_domains = set(config_data.get("allowed_domains") or [])

                budgets = config_data.get("budgets") or {}
                settings.max_actions_per_task = budgets.get("max_actions_per_task", 20)
                settings.timeout_seconds = budgets.get("timeout_seconds", 300)

                actions = config_data.get("actions") or {}
                settings.require_approval_for = set(actions.get("require_approval_for") or [])
                settings.approval_timeout_seconds = actions.get("approval_timeout_seconds", 300)

                retention = config_data.get("retention") or {}
                settings.max_log_age_days = retention.get("max_log_age_days", 7)
                settings.max_screenshots_age_days = retention.get("max_screenshots_age_days", 7)
            except Exception as e:
                # Log or print configuration error, load default parameters
                print(f"Warning: Failed to load security configuration file: {e}")

        # Ensure workspace exists
        settings.workspace_dir.mkdir(parents=True, exist_ok=True)
        return settings


# Global settings instance
settings = Settings.load()
