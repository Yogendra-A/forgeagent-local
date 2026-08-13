import os
import pytest
from pathlib import Path
from forge_agent.desktop.automation import desktop_automation
from forge_agent.config.settings import settings

# Skip native UI tests in CI/headless environments unless RUN_NATIVE_TESTS env var is set
RUN_NATIVE = os.environ.get("RUN_NATIVE_TESTS") == "1"

@pytest.mark.skipif(not RUN_NATIVE, reason="Requires native Windows desktop environment and RUN_NATIVE_TESTS=1")
def test_notepad_native_automation():
    # 1. Open Notepad
    res = desktop_automation.open_notepad()
    assert "opened" in res.lower()
    
    # 2. Write content
    test_text = "ForgeAgent integration test content."
    res = desktop_automation.write_notepad(test_text)
    assert "written" in res.lower()
    
    # 3. Save note
    filename = "integration_test_note.txt"
    target_path = settings.workspace_dir / filename
    res = desktop_automation.save_notepad(filename)
    assert "saved" in res.lower()
    
    # Verify file content
    assert target_path.exists()
    with open(target_path, "r", encoding="utf-8") as f:
        content = f.read()
    assert "ForgeAgent integration test content" in content
    
    # Cleanup
    os.remove(target_path)
