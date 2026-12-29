import pytest

from forge_agent.desktop import automation as desktop_module
from forge_agent.desktop.automation import DesktopAutomation


def test_desktop_takeover_listener_without_pynput(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(desktop_module, "keyboard", None)
    da = DesktopAutomation()
    # Should degrade safely without raising when pynput is unavailable
    da.start_takeover_listener(lambda _reason: None)


def test_desktop_operations_fail_safely_without_pywinauto(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(desktop_module, "pywinauto", None)
    monkeypatch.setattr(desktop_module, "send_keys", None)
    da = DesktopAutomation()

    with pytest.raises(RuntimeError, match="pywinauto"):
        da.open_notepad()

    with pytest.raises(RuntimeError, match="pywinauto"):
        da.write_notepad("hello")

    with pytest.raises(RuntimeError, match="pywinauto"):
        da.save_notepad("note.txt")
