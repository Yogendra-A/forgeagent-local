import subprocess
import time
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    import pywinauto
    from pynput import keyboard
    from pywinauto.keyboard import send_keys
else:
    try:
        import pywinauto
        from pynput import keyboard
        from pywinauto.keyboard import send_keys
    except ImportError:
        pywinauto = None
        keyboard = None
        send_keys = None

from forge_agent.config.settings import settings
from forge_agent.policy.engine import policy_engine


class DesktopAutomation:
    def __init__(self) -> None:
        self.app: Optional[pywinauto.Application] = None
        self.hotkey_listener: Optional[keyboard.GlobalHotKeys] = None

    def start_takeover_listener(self, on_stop_callback: Callable[[str], None]) -> None:
        """Starts a background thread listening for emergency stop chords."""
        if keyboard is None:
            print("Warning: Global hotkey listener unavailable (pynput not installed).")
            return
        try:
            self.hotkey_listener = keyboard.GlobalHotKeys(
                {
                    "<ctrl>+<alt>+<shift>+x": lambda: on_stop_callback(
                        "emergency_stop (Ctrl+Alt+Shift+X)"
                    ),
                    "<ctrl>+<alt>+<shift>+q": lambda: on_stop_callback(
                        "user_takeover (Ctrl+Alt+Shift+Q)"
                    ),
                }
            )
            self.hotkey_listener.start()
            print("Takeover listener started. Chords active: Ctrl+Alt+Shift+X, Ctrl+Alt+Shift+Q")
        except Exception as e:
            print(f"Warning: Failed to start global hotkey listener (headless environment?): {e}")

    def stop_takeover_listener(self) -> None:
        if self.hotkey_listener:
            try:
                self.hotkey_listener.stop()
            except Exception:
                pass

    def open_notepad(self) -> str:
        """Launch Notepad process natively on Windows."""
        if pywinauto is None:
            raise RuntimeError("Windows desktop automation requires pywinauto on win32.")
        try:
            # Launch notepad
            self.app = pywinauto.Application(backend="uia").start("notepad.exe")
            time.sleep(1.0)
            return "Notepad opened successfully."
        except Exception as e:
            raise RuntimeError(f"Failed to launch Notepad: {e}")

    def write_notepad(self, text: str) -> str:
        """Connect to active Notepad and input text using keyboard inputs."""
        if pywinauto is None or send_keys is None:
            raise RuntimeError("Windows desktop automation requires pywinauto on win32.")
        try:
            # Re-connect to Notepad
            app = pywinauto.Application(backend="uia").connect(path="notepad.exe")
            dlg = app.top_window()
            dlg.set_focus()
            time.sleep(0.5)

            # Send keys to write text.
            # We use type_keys or keyboard send_keys. send_keys is very robust.
            # To handle special characters, we can copy to clipboard and paste, or send keys safely.
            import win32clipboard  # part of pywin32

            old_text = None
            try:
                win32clipboard.OpenClipboard()
                if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                    old_text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                win32clipboard.CloseClipboard()
            except Exception:
                pass

            try:
                win32clipboard.OpenClipboard()
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text)
                win32clipboard.CloseClipboard()
            except Exception as e:
                # If clipboard open fails, raise to use fallback typing
                raise e

            # Send Paste shortcut (Ctrl+V)
            send_keys("^v")
            time.sleep(0.5)

            # Restore previous clipboard contents
            if old_text is not None:
                try:
                    win32clipboard.OpenClipboard()
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(old_text)
                    win32clipboard.CloseClipboard()
                except Exception:
                    pass

            return "Text written into Notepad."
        except Exception:
            # Fallback to direct keyboard simulation if clipboard fails
            try:
                send_keys(text, with_spaces=True)
                return "Text written into Notepad (keyboard fallback)."
            except Exception as e2:
                raise RuntimeError(f"Failed to write into Notepad: {e2}")

    def save_notepad(self, filename: str) -> str:
        """Open the save dialog, resolve target path, verify, and write."""
        if pywinauto is None or send_keys is None:
            raise RuntimeError("Windows desktop automation requires pywinauto on win32.")
        target_path = settings.workspace_dir / filename
        if not policy_engine.is_safe_path(str(target_path)):
            raise PermissionError(f"Save destination '{target_path}' escapes workspace limits.")

        try:
            # Ensure workspace directory exists
            settings.workspace_dir.mkdir(parents=True, exist_ok=True)

            # Never silently overwrite a user file. A future overwrite tool must have
            # its own approval binding and verification flow.
            if target_path.exists():
                raise FileExistsError(f"Refusing to overwrite existing file: {target_path}")

            app = pywinauto.Application(backend="uia").connect(path="notepad.exe")
            dlg = app.top_window()
            dlg.set_focus()

            # Send Save shortcut (Ctrl+S)
            send_keys("^s")
            time.sleep(1.0)

            # Type path and hit ENTER
            send_keys(str(target_path) + "{ENTER}")
            time.sleep(1.0)

            # Close notepad
            send_keys("%{F4}")
            return f"Notepad content saved to {target_path}."
        except Exception as e:
            raise RuntimeError(f"Failed to save Notepad: {e}")

    def explorer_create_folder(self, folder_name: str) -> str:
        """Create an approved folder and reveal its workspace in File Explorer."""
        target_path = settings.workspace_dir / folder_name
        if not policy_engine.is_safe_path(str(target_path)):
            raise PermissionError(f"Folder destination '{target_path}' escapes workspace limits.")

        try:
            target_path.mkdir(parents=True, exist_ok=True)

            # Native action: open File Explorer focused on the workspace folder
            subprocess.Popen(["explorer.exe", str(settings.workspace_dir)], shell=False)
            time.sleep(1.0)
            return f"Folder '{folder_name}' created and revealed in File Explorer."
        except Exception as e:
            raise RuntimeError(f"Failed to create folder or launch File Explorer: {e}")


# Global desktop automation instance
desktop_automation = DesktopAutomation()
