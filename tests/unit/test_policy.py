import pytest
from pathlib import Path
import tempfile
import os
import time
from forge_agent.policy.engine import PolicyEngine
from forge_agent.config.settings import settings

def test_safe_path_check():
    # Setup temporary directory representing workspace
    with tempfile.TemporaryDirectory() as temp_dir:
        workspace_path = Path(temp_dir).resolve()
        engine = PolicyEngine(workspace_dir=workspace_path)
        
        # Test safe path inside workspace
        safe_file = workspace_path / "note.txt"
        assert engine.is_safe_path(str(safe_file)) == True
        
        # Test directory traversal escape
        unsafe_file = workspace_path / ".." / "outside.txt"
        assert engine.is_safe_path(str(unsafe_file)) == False

        # Test symlink escape check (Only run if OS supports symlinks)
        try:
            outside_dir = Path(temp_dir).parent / "outside_dir"
            outside_dir.mkdir(exist_ok=True)
            outside_file = outside_dir / "secret.txt"
            outside_file.write_text("secrets")
            
            link_path = workspace_path / "escaped_link"
            os.symlink(str(outside_file), str(link_path))
            
            # Should detect resolved path points outside workspace and reject
            assert engine.is_safe_path(str(link_path)) == False
            os.remove(str(link_path))
            outside_dir.rmdir()
        except (OSError, NotImplementedError):
            pass  # Pass if environment lacks privilege to make symlinks

def test_application_allowlist():
    engine = PolicyEngine()
    
    # We loaded allowed applications from settings
    # Notepad.exe should be true, malicious.exe false
    settings.allowed_applications = {"notepad.exe", "explorer.exe"}
    assert engine.is_allowed_application("notepad.exe") == True
    assert engine.is_allowed_application("C:\\Windows\\notepad.exe") == True
    assert engine.is_allowed_application("malicious.exe") == False

def test_domain_allowlist():
    engine = PolicyEngine()
    settings.allowed_domains = {"google.com", "wikipedia.org"}
    
    assert engine.is_allowed_domain("https://google.com") == True
    assert engine.is_allowed_domain("https://en.wikipedia.org/wiki/Main_Page") == True
    assert engine.is_allowed_domain("https://malicious-site.com") == False
    assert engine.is_allowed_domain("https://127.0.0.1:8000/api") == True  # Localhost is allowed

def test_budget_checking():
    engine = PolicyEngine()
    settings.max_actions_per_task = 5
    settings.timeout_seconds = 60
    
    # Within budget
    ok, err = engine.check_budget(3, time.time() - 10)
    assert ok == True
    
    # Action count exceeded
    ok, err = engine.check_budget(6, time.time() - 10)
    assert ok == False
    assert "exceeded budget" in err.lower()
    
    # Timeout exceeded
    ok, err = engine.check_budget(3, time.time() - 70)
    assert ok == False
    assert "timed out" in err.lower()
