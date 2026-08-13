import pytest
from forge_agent.browser.automation import browser_automation
from forge_agent.config.settings import settings

def test_playwright_browser_search():
    # Attempt to start Playwright headless.
    # If browser binary is not installed, fail-safe skip test
    try:
        browser_automation.start(headless=True)
    except Exception as e:
        pytest.skip(f"Playwright browser could not be started: {e}")

    try:
        # Search query (domain allowlist contains wikipedia.org, google.com etc)
        results = browser_automation.search("wikipedia")
        assert len(results) > 0
        assert "title" in results[0]
        assert "url" in results[0]
    finally:
        browser_automation.stop()
