from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote_plus

from playwright.sync_api import BrowserContext, Download, Page, Playwright, sync_playwright

from forge_agent.audit.logger import audit_logger
from forge_agent.config.settings import settings
from forge_agent.policy.engine import policy_engine


class BrowserAutomation:
    def __init__(self) -> None:
        self.playwright: Optional[Playwright] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._downloads_enabled = False

    def start(self, headless: bool = False) -> None:
        """Initialize the long-lived Playwright browser context."""
        if self.playwright:
            return

        try:
            self.playwright = sync_playwright().start()
            # Start persistent or standard browser session
            # We use standard chromium browser with persistent context path
            profile_dir = settings.workspace_dir / "browser_profile"
            profile_dir.mkdir(parents=True, exist_ok=True)

            self.context = self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir), headless=headless, accept_downloads=False
            )

            # Setup safety listeners on context pages
            self.context.on("page", self._register_page_listeners)

            # Create default page
            if self.context.pages:
                self.page = self.context.pages[0]
            else:
                self.page = self.context.new_page()

            self._register_page_listeners(self.page)
            print("Persistent Playwright browser context initialized.")
        except Exception as e:
            self.playwright = None
            raise RuntimeError(
                f"Failed to start Playwright browser: {e}. "
                "Ensure Playwright is installed with 'playwright install'."
            )

    def stop(self) -> None:
        """Close browser context."""
        if self.context:
            try:
                self.context.close()
            except Exception:
                pass
            self.context = None
        if self.playwright:
            try:
                self.playwright.stop()
            except Exception:
                pass
            self.playwright = None
        self.page = None

    def enable_downloads(self, enabled: bool) -> None:
        self._downloads_enabled = enabled

    def _check_navigation_policy(self, url: str, page: Page) -> None:
        """Dynamically evaluate whether domain navigations/redirects comply with allowlist rules."""
        # Allow default/blank system pages
        if url in ("about:blank", "chrome://newtab/"):
            return

        if not policy_engine.is_allowed_domain(url):
            # Intercept and abort navigation
            try:
                page.goto("about:blank")
            except Exception:
                pass
            audit_logger.log_action(
                "SYSTEM", "policy_denied_navigation", {"url": url}, level="WARNING"
            )
            raise PermissionError(f"Navigation to blocked domain '{url}' was intercepted.")

    def _handle_download(self, download: Download) -> None:
        """Intercept browser downloads. Cancel by default unless explicitly approved."""
        if not self._downloads_enabled:
            try:
                download.cancel()
            except Exception:
                pass
            audit_logger.log_action(
                "SYSTEM", "download_blocked", {"url": download.url}, level="WARNING"
            )
            return

        # Save approved download strictly to designated workspace subfolder
        download_dir = (settings.workspace_dir / "downloads").resolve()
        download_dir.mkdir(parents=True, exist_ok=True)

        # Enforce basename to prevent directory traversal
        safe_filename = Path(download.suggested_filename).name
        target_path = (download_dir / safe_filename).resolve()

        if not target_path.is_relative_to(download_dir):
            try:
                download.cancel()
            except Exception:
                pass
            audit_logger.log_action(
                "SYSTEM",
                "download_blocked_traversal",
                {"filename": download.suggested_filename},
                level="WARNING",
            )
            return

        try:
            download.save_as(str(target_path))
            # DO NOT auto-open downloaded files. Just log path.
            audit_logger.log_action(
                "SYSTEM", "download_saved", {"url": download.url, "path": str(target_path)}
            )
        except Exception as e:
            audit_logger.log_action(
                "SYSTEM", "download_failed", {"url": download.url, "error": str(e)}, level="ERROR"
            )

    def _register_page_listeners(self, page: Page) -> None:
        """Bind dynamic security policies to all pages and tabs."""
        # Enforce domain allowlist on all navigations, redirects, and frame load events
        page.on("framenavigated", lambda frame: self._check_navigation_policy(frame.url, page))
        # Handle and block downloads
        page.on("download", self._handle_download)

    def navigate(self, url: str) -> str:
        """Safe wrapper to visit a webpage."""
        self.start()
        if not self.page:
            raise RuntimeError("Browser not initialized.")

        # Check policy before visiting
        self._check_navigation_policy(url, self.page)

        try:
            self.page.goto(url, wait_until="domcontentloaded")
            return f"Navigated successfully to {url}"
        except Exception as e:
            raise RuntimeError(f"Navigation failed: {e}")

    def search(self, query: str) -> List[Dict[str, str]]:
        """Perform search query and extract text summaries. Treats results as untrusted input."""
        self.start()
        if not self.page:
            raise RuntimeError("Browser not initialized.")

        # DuckDuckGo HTML search is lightweight and fast
        search_url = f"https://www.google.com/search?q={quote_plus(query)}"
        self.navigate(search_url)

        results = []
        try:
            # Query results from DuckDuckGo HTML structure
            self.page.wait_for_selector("a", timeout=5000)
            elements = self.page.query_selector_all("a")

            for elem in elements:
                link = elem.get_attribute("href") or ""
                title = elem.inner_text().strip()
                if "/url?q=" in link:
                    from urllib.parse import unquote

                    try:
                        link = unquote(link.split("/url?q=")[1].split("&")[0])
                    except Exception:
                        pass
                if not title or not link.startswith("http"):
                    continue
                snippet = ""

                # Treat all page-provided content as untrusted input.
                results.append(
                    {
                        "title": title.replace("{", "[").replace("}", "]"),
                        "snippet": snippet.replace("{", "[").replace("}", "]"),
                        "url": link.strip(),
                    }
                )
                if len(results) == 5:
                    break
        except Exception as e:
            # Fallback mock search results if offline or timeout
            print(f"Warning: Playwright search query failed ({e}). Returning offline results.")
            results = [
                {
                    "title": "Offline Result for: " + query,
                    "snippet": "You are offline or the page failed to load.",
                    "url": "http://localhost",
                }
            ]

        return results


# Global browser automation instance
browser_automation = BrowserAutomation()
