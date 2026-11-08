from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BrowserObservation:
    observed: bool
    title: str = ""
    health_status: str = ""
    url: str = ""
    reason: str = ""


def _default_executable() -> str | None:
    candidates = (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Users\kafsh\AppData\Local\Google\Chrome\Application\chrome.exe"),
    )
    return next((str(path) for path in candidates if path.exists()), None)


def observe_notebook(origin: str, executable_path: str | None) -> BrowserObservation:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return BrowserObservation(False, reason="playwright package unavailable")
    executable = executable_path or _default_executable()
    if not executable:
        return BrowserObservation(False, reason="browser executable unavailable")
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=executable)
            try:
                page = browser.new_page()
                page.goto(origin.rstrip("/") + "/#notebook", wait_until="networkidle", timeout=10000)
                heading = page.locator("h1").first.text_content() or ""
                body = page.locator("body").text_content() or ""
                health = page.evaluate("""async () => (await (await fetch('/health')).json()).status""")
                if heading.strip() != "Notebook" or "Enforcement is unverified" not in body or health != "ok":
                    return BrowserObservation(False, reason="notebook page or live health assertion failed", url=page.url)
                return BrowserObservation(True, title=heading.strip(), health_status=str(health), url=page.url)
            finally:
                browser.close()
    except Exception as error:  # fail closed: browser errors are absence of observation
        return BrowserObservation(False, reason=str(error))
