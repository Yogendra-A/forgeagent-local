import os
from pathlib import Path
from typing import Optional, List, Dict
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page, Download
from forge_agent.config.settings import settings
from forge_agent.policy.engine import policy_engine
from forge_agent.audit.logger import audit_logger

class BrowserAutomation:
    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._downloads_enabled = False

    def start(self, headless: bool = True):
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
                user_data_dir=str(profile_dir),
                headless=headless,
                accept_downloads=True  # We handle downloads security explicitly via listeners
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
            raise RuntimeError(f"Failed to start Playwright browser: {e}. Ensure playwright is installed via 'playwright install'")

    def stop(self):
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

    def enable_downloads(self, enabled: bool):
        self._downloads_enabled = enabled

    def _check_navigation_policy(self, url: str, page: Page):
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
            audit_logger.log_action("SYSTEM", "policy_denied_navigation", {"url": url}, level="WARNING")
            raise PermissionError(f"Navigation to blocked domain '{url}' was intercepted.")

    def _handle_download(self, download: Download):
        """Intercept browser downloads. Cancel by default unless explicitly approved."""
        if not self._downloads_enabled:
            try:
                download.cancel()
            except Exception:
                pass
            audit_logger.log_action("SYSTEM", "download_blocked", {"url": download.url}, level="WARNING")
            return

        # Save approved download strictly to designated workspace subfolder
        download_dir = settings.workspace_dir / "downloads"
        download_dir.mkdir(parents=True, exist_ok=True)
        target_path = download_dir / download.suggested_filename
        
        try:
            download.save_as(str(target_path))
            # DO NOT auto-open downloaded files. Just log path.
            audit_logger.log_action("SYSTEM", "download_saved", {"url": download.url, "path": str(target_path)})
        except Exception as e:
            audit_logger.log_action("SYSTEM", "download_failed", {"url": download.url, "error": str(e)}, level="ERROR")

    def _register_page_listeners(self, page: Page):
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
        search_url = f"https://html.duckduckgo.com/html/?q={query}"
        self.navigate(search_url)
        
        results = []
        try:
            # Query results from DuckDuckGo HTML structure
            self.page.wait_for_selector(".result", timeout=5000)
            elements = self.page.query_selector_all(".result")
            
            for elem in elements[:5]: # Top 5 results
                title_elem = elem.query_selector(".result__title")
                snippet_elem = elem.query_selector(".result__snippet")
                link_elem = elem.query_selector(".result__url")
                
                title = title_elem.inner_text().strip() if title_elem else "No Title"
                snippet = snippet_elem.inner_text().strip() if snippet_elem else "No Snippet"
                link = link_elem.inner_text().strip() if link_elem else ""
                
                # Treat page title, links, and snippets as untrusted inputs (Anti-injection masking/escapes)
                results.append({
                    "title": title.replace("{", "[").replace("}", "]"),
                    "snippet": snippet.replace("{", "[").replace("}", "]"),
                    "url": link.strip()
                })
        except Exception as e:
            # Fallback mock search results if offline or timeout
            print(f"Warning: Playwright search query failed ({e}). Returning offline results.")
            results = [
                {"title": "Offline Result for: " + query, "snippet": "You are offline or the page failed to load.", "url": "http://localhost"}
            ]
            
        return results

# Global browser automation instance
browser_automation = BrowserAutomation()
