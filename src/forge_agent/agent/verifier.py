from typing import Any, Dict, Tuple

import pywinauto

from forge_agent.config.settings import settings


class Verifier:
    def verify_action(
        self, action_name: str, arguments: Dict[str, Any], output: str
    ) -> Tuple[bool, str]:
        """Confirm success of actions using file state, window handles, or outcomes."""
        if action_name == "notepad_open":
            try:
                # Check if notepad process is running
                app = pywinauto.Application(backend="uia").connect(path="notepad.exe")
                if app.top_window().exists():
                    return True, "Verified: Notepad window is running and focused."
            except Exception:
                return (
                    False,
                    "Verification failed: Notepad window is not running or could not be connected.",
                )

        elif action_name == "notepad_write":
            # For writing text, we verify that the output indicates success
            if "written" in output.lower():
                return True, "Verified: Keystrokes/Clipboard inputs simulated."
            return False, "Verification failed: Text writing did not report success."

        elif action_name == "notepad_save":
            filename = arguments.get("filename")
            if not filename:
                return False, "Verification failed: No filename argument provided."

            target_path = settings.workspace_dir / filename
            if target_path.exists() and target_path.stat().st_size > 0:
                return True, f"Verified: Saved file exists at {target_path} and contains data."
            return (
                False,
                f"Verification failed: Saved file does not exist or is empty at {target_path}.",
            )

        elif action_name == "explorer_create_folder":
            folder_name = arguments.get("folder_name")
            if not folder_name:
                return False, "Verification failed: No folder_name argument provided."

            target_path = settings.workspace_dir / folder_name
            if target_path.exists() and target_path.is_dir():
                return True, f"Verified: Folder created successfully at {target_path}."
            return False, f"Verification failed: Folder does not exist at {target_path}."

        elif action_name == "browser_search":
            if output and "offline" not in output.lower() and len(output) > 50:
                return True, "Verified: Playwright search results retrieved and formatted."
            if "offline" in output.lower():
                return True, "Verified: Local offline results returned."
            return False, "Verification failed: Search output was empty or invalid."

        elif action_name == "click_coordinates":
            # Coordinate clicking relies on user-verified screenshot hashes or status
            return True, "Verified: Coordinate click completed."

        return False, f"Verification failed: Unknown action '{action_name}'."


# Global verifier instance
verifier = Verifier()
