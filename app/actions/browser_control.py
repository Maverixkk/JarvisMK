"""A browser window Jarvis drives himself (rewritten from scratch Nov 22 for the public release plan: none of the
original Mark XXXV code is left in this file). Windows only, like the rest of Jarvis.

Used by the flight finder (open the Google Flights page, read its text) and by multi-step tasks. It's its own
browser window (Playwright), not the user's open browser: the one the user picked with "use Brave" if it can be
driven, else the default browser, else the Chromium that comes with Playwright. One window, one tab, reused.

Actions: go_to (url) · search (query, engine google/bing/duckduckgo) · click (text or selector) · type (text,
selector, clear_first) · scroll (direction, amount) · press (key) · get_text · fill_form (fields {selector: value})
· smart_click (description) · smart_type (description, text) · close.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import shutil
import threading
from pathlib import Path
from urllib.parse import quote_plus

SEARCH_URLS = {
    "google": "https://www.google.com/search?q={}",
    "bing": "https://www.bing.com/search?q={}",
    "duckduckgo": "https://duckduckgo.com/?q={}",
}
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
_KINDS = {"button": ("button", "btn"), "link": ("link",), "searchbox": ("search",), "textbox": ("input", "field")}


# ── which browser ───────────────────────────────────────────────────────────────────────────────────────────────
def default_browser_id() -> str:
    """Windows' "open web links with" choice, e.g. "chromehtml", "bravehtml", "operagxstable" ("" if unknown)."""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return str(winreg.QueryValueEx(k, "ProgId")[0]).lower()
    except Exception:
        return ""


def _opera_exe():
    """Opera / Opera GX aren't on PATH; Windows records where they are."""
    try:
        import winreg
    except ImportError:
        return None
    spots = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe",
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\launcher.exe",
             r"SOFTWARE\Clients\StartMenuInternet\OperaStable\shell\open\command",
             r"SOFTWARE\Clients\StartMenuInternet\OperaGXStable\shell\open\command")
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for spot in spots:
            try:
                with winreg.OpenKey(hive, spot) as k:
                    cmd = str(winreg.QueryValue(k, None))
            except OSError:
                continue
            exe = cmd.strip().lstrip('"').split('"')[0].split(" --")[0].strip()
            if exe and Path(exe).exists():
                return exe
    return None


def pick_browser(browser_id: str) -> dict:
    """How to start it: {"engine": chromium/firefox, "exe": path or None, "channel": msedge/chrome or None,
    "opera": bool}."""
    b = browser_id or ""
    if "firefox" in b or "mozilla" in b:
        return {"engine": "firefox", "exe": None, "channel": None, "opera": False}
    if "edge" in b:
        return {"engine": "chromium", "exe": None, "channel": "msedge", "opera": False}
    if "opera" in b:
        exe = _opera_exe() or shutil.which("opera.exe")
        if exe:
            return {"engine": "chromium", "exe": exe, "channel": None, "opera": True}
    for word in ("brave", "vivaldi", "chrome"):
        if word in b:
            exe = shutil.which(word + ".exe")
            if exe:
                return {"engine": "chromium", "exe": exe, "channel": None, "opera": False}
    if not b or "chrome" in b:
        return {"engine": "chromium", "exe": None, "channel": "chrome", "opera": False}
    return {"engine": "chromium", "exe": None, "channel": None, "opera": False}


def _chosen() -> dict:
    """The browser they asked for ("use Brave") beats Windows' default."""
    browser_id, picked = default_browser_id(), ""
    try:
        import browsers
        picked = browsers.preferred() or ""
    except Exception:
        pass
    how = pick_browser(picked.lower().replace(" ", "") if picked else browser_id)
    try:
        import browsers
        if picked and picked != "Edge" and browsers.is_chromium(picked) and browsers.exe_of(picked):
            how["exe"] = browsers.exe_of(picked)          # (Brave / Vivaldi aren't on PATH)
    except Exception:
        pass
    return how


# ── the window, on a thread of its own ─────────────────────────────────────────────────────────────────────────
class _Window:
    """Playwright's async calls all happen on one background loop; callers on any thread wait for the result."""

    def __init__(self):
        self.loop = None
        self.pw = self.browser = self.context = self.page = None
        self._lock = threading.Lock()

    def _ensure_loop(self):
        with self._lock:
            if self.loop is not None:
                return
            ready = threading.Event()

            def run():
                self.loop = asyncio.new_event_loop()
                asyncio.set_event_loop(self.loop)
                ready.set()
                self.loop.run_forever()

            threading.Thread(target=run, daemon=True, name="jarvis-browser").start()
            ready.wait(10)

    def do(self, job, timeout: int = 30):
        self._ensure_loop()
        return asyncio.run_coroutine_threadsafe(job, self.loop).result(timeout=timeout)

    async def _start(self):
        if self.pw is None:
            from playwright.async_api import async_playwright
            self.pw = await async_playwright().start()
        if self.browser is not None and self.browser.is_connected():
            return
        how = _chosen()
        opts = {"headless": False}
        if how["engine"] == "chromium":
            flags = ["--start-maximized"]
            if how["opera"]:                              # (some Opera GX builds start in a private window)
                flags += ["--disable-features=OperaPrivacyMode", "--no-private"]
            opts["args"] = flags
        if how["exe"]:
            opts["executable_path"] = how["exe"]
        elif how["channel"]:
            opts["channel"] = how["channel"]
        try:
            self.browser = await getattr(self.pw, how["engine"]).launch(**opts)
            print(f"[Browser] started {how['engine']} {how['exe'] or how['channel'] or '(built in)'}")
        except Exception as e:
            print(f"[Browser] couldn't start that browser ({e}); using the built-in Chromium")
            self.browser = await self.pw.chromium.launch(headless=False, args=["--start-maximized"])
        self.context = None

    async def tab(self):
        await self._start()
        if self.context is None:
            self.context = await self.browser.new_context(viewport=None, user_agent=_UA)
        if self.page is None or self.page.is_closed():
            self.page = await self.context.new_page()
        return self.page

    async def close(self):
        if self.browser is not None:
            await self.browser.close()
        if self.pw is not None:
            await self.pw.stop()
        self.pw = self.browser = self.context = self.page = None


_win = _Window()


def _timed_out(e) -> bool:
    return type(e).__name__ == "TimeoutError"


# ── what each action does (all run on the browser's loop) ──────────────────────────────────────────────────────
async def go_to(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return "Which page?"
    if not url.startswith("http"):
        url = "https://" + url
    page = await _win.tab()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=15000)
        return f"Opened {page.url}"
    except Exception as e:
        return f"The page took too long to load: {url}" if _timed_out(e) else f"I couldn't open {url}: {e}"


async def search(query: str, engine: str = "google") -> str:
    pattern = SEARCH_URLS.get((engine or "google").lower(), SEARCH_URLS["google"])
    return await go_to(pattern.format(quote_plus(query or "")))


async def click(selector=None, text=None) -> str:
    if not (selector or text):
        return "What should I click?"
    page = await _win.tab()
    try:
        if text:
            await page.get_by_text(text, exact=False).first.click(timeout=8000)
            return f"Clicked '{text}'."
        await page.click(selector, timeout=8000)
        return f"Clicked {selector}."
    except Exception as e:
        return "I couldn't find that on the page, or it can't be clicked." if _timed_out(e) else \
            f"The click didn't work: {e}"


async def _fill(box, text: str, clear: bool, delay: int = 50, wait: int = 8000):
    """(wait: how long to look for the box, in ms. Without it Playwright looks for 30 s, which used the whole time
    allowed for the action, so the next way of finding the box never got a turn.)"""
    if clear:
        await box.clear(timeout=wait)
    await box.type(text, delay=delay, timeout=wait)


async def type_text(selector=None, text: str = "", clear_first: bool = True) -> str:
    page = await _win.tab()
    try:
        await _fill(page.locator(selector).first if selector else page.locator(":focus"), text, clear_first)
        return "Typed it."
    except Exception as e:
        return f"I couldn't type there: {e}"


async def scroll(direction: str = "down", amount: int = 500) -> str:
    page = await _win.tab()
    try:
        await page.mouse.wheel(0, -int(amount) if direction == "up" else int(amount))
        return f"Scrolled {direction}."
    except Exception as e:
        return f"I couldn't scroll: {e}"


async def press(key: str) -> str:
    page = await _win.tab()
    try:
        await page.keyboard.press(key)
        return f"Pressed {key}."
    except Exception as e:
        return f"I couldn't press {key}: {e}"


async def page_text(limit: int = 4000) -> str:
    page = await _win.tab()
    try:
        return (await page.inner_text("body"))[:limit]
    except Exception as e:
        return f"I couldn't read the page: {e}"


async def fill_form(fields: dict) -> str:
    page = await _win.tab()
    done, failed = [], []
    for selector, value in (fields or {}).items():
        try:
            await _fill(page.locator(selector).first, str(value), True, delay=40, wait=5000)
            done.append(selector)
        except Exception as e:
            failed.append(f"{selector} ({str(e).splitlines()[0][:80]})")
    said = f"Filled {len(done)} field(s)" + (f": {', '.join(done)}" if done else "")
    return said + (f". Couldn't fill: {'; '.join(failed)}" if failed else ".")


async def smart_click(description: str) -> str:
    page = await _win.tab()
    words = (description or "").lower()
    tries = [(kind, page.get_by_role(kind)) for kind, hints in _KINDS.items() if any(h in words for h in hints)]
    tries += [("text", page.get_by_text(description, exact=False)),
              ("placeholder", page.get_by_placeholder(description, exact=False))]
    for how, found in tries:
        try:
            await found.first.click(timeout=5000)
            return f"Clicked '{description}' (found by {how})."
        except Exception:
            continue
    return f"I couldn't find '{description}' on the page."


async def smart_type(description: str, text: str) -> str:
    page = await _win.tab()
    for how, found in (("placeholder", page.get_by_placeholder(description, exact=False)),
                       ("label", page.get_by_label(description, exact=False)),
                       ("first text box", page.get_by_role("textbox"))):
        try:
            await _fill(found.first, text, True, wait=5000)
            return f"Typed into '{description}' (found by {how})."
        except Exception:
            continue
    return f"I couldn't find a box for '{description}'."


async def close() -> str:
    await _win.close()
    return "Closed the browser."


def browser_control(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "").strip().lower()
    jobs = {
        "go_to": lambda: go_to(p.get("url", "")),
        "search": lambda: search(p.get("query", ""), p.get("engine", "google")),
        "click": lambda: click(p.get("selector"), p.get("text")),
        "type": lambda: type_text(p.get("selector"), p.get("text", ""), p.get("clear_first", True)),
        "scroll": lambda: scroll(p.get("direction", "down"), p.get("amount", 500)),
        "fill_form": lambda: fill_form(p.get("fields") or {}),
        "smart_click": lambda: smart_click(p.get("description", "")),
        "smart_type": lambda: smart_type(p.get("description", ""), p.get("text", "")),
        "get_text": lambda: page_text(),
        "press": lambda: press(p.get("key", "Enter")),
        "close": lambda: close(),
    }
    if action not in jobs:
        said = f"I don't know the browser action '{action}'."
    else:
        try:
            said = _win.do(jobs[action](), timeout=90 if action == "fill_form" else 30)
        except concurrent.futures.TimeoutError:
            said = "The browser took too long."
        except Exception as e:
            said = f"The browser ran into a problem: {e}"
    print(f"[Browser] {said[:80]}")
    if player:
        player.write_log(f"[Browser] {said[:60]}")
    return said
