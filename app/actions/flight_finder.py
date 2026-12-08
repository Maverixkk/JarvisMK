"""Flight search (rewritten from scratch Nov 22 for the public release plan: none of the original Mark XXXV code is
left in this file).

Opens Google Flights for the trip in the browser, reads the page, has the AI pick out up to five flights, and says
them (with the cheapest). With `save`, a text report goes on the Desktop and opens in Notepad.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from datetime import date as _date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

CABINS = {"economy": "1", "premium": "2", "business": "3", "first": "4"}
MONTHS = {m: i for i, m in enumerate(("january february march april may june july august september october "
                                      "november december").split(), 1)}
WAIT_FOR_PAGE = 5                                      # seconds Google Flights gets to load its results


def to_iso(text: str) -> str:
    """Any way of writing a day -> YYYY-MM-DD ("2026-12-20", "20/12/2026", "tomorrow", "December 20")."""
    t = (text or "").strip()
    low = t.lower()
    now = datetime.now()
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    for pattern in ("%m/%d/%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    if "tomorrow" in low:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    if "today" in low or "tonight" in low:
        return now.strftime("%Y-%m-%d")
    try:                                               # ("next Friday", "the 3rd of next month")
        from claude_client import client
        got = client.chat(f"Today is {now:%Y-%m-%d}. Which date is '{t}'? Reply with YYYY-MM-DD only.",
                          system="You turn date expressions into YYYY-MM-DD. Reply with the date only.").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", got):
            return got
    except Exception as e:
        print(f"[Flights] the AI couldn't read the date ({e})")
    for name, num in MONTHS.items():
        if name in low or (len(low) >= 3 and re.search(rf"\b{name[:3]}\b", low)):
            d = re.search(r"\b(\d{1,2})\b", low)
            if d:
                year = now.year + (1 if (num, int(d[1])) < (now.month, now.day) else 0)
                try:
                    return _date(year, num, int(d[1])).isoformat()
                except ValueError:
                    pass
    print(f"[Flights] couldn't read the date {t!r}; using today")
    return now.strftime("%Y-%m-%d")


def flights_url(origin: str, dest: str, day: str, back: str | None, people: int, cabin: str) -> str:
    q = f"Flights from {origin} to {dest} on {day}" + (f" returning {back}" if back else "")
    return (f"https://www.google.com/travel/flights?q={quote_plus(q)}&curr=USD&cabin={CABINS.get(cabin, '1')}"
            f"&adults={people}")


def _read_results_page(url: str) -> str:
    from actions.browser_control import browser_control
    browser_control({"action": "go_to", "url": url})
    time.sleep(WAIT_FOR_PAGE)
    return browser_control({"action": "get_text"}) or ""


def _pick_flights(page: str, origin: str, dest: str, day: str) -> list:
    from claude_client import client
    ask = (f"This is the text of a Google Flights page for {origin} to {dest} on {day}:\n\n{page[:12000]}\n\n"
           "List up to 5 of the flights on it as a JSON array of objects with these keys: airline, departure "
           "(HH:MM), arrival (HH:MM), duration, stops (a number), price, currency. If there are none, give [].")
    try:
        got = client.chat_json(ask, system="Reply with valid JSON only.")
        return [f for f in got if isinstance(f, dict)] if isinstance(got, list) else []
    except Exception as e:
        print(f"[Flights] couldn't read the flights off the page ({e})")
        return []


def _price_number(f: dict) -> int:
    digits = re.sub(r"\D", "", str(f.get("price") or ""))
    return int(digits) if digits else 10 ** 9


def _stops_words(n) -> str:
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return str(n)
    return "non-stop" if n == 0 else f"{n} stop" + ("s" if n > 1 else "")


def _say(flights: list, origin: str, dest: str, day: str) -> str:
    if not flights:
        return (f"I couldn't find any flights from {origin} to {dest} on {day}, sir. The page may not have "
                f"loaded correctly.")
    said = [f"Here are the top flights from {origin} to {dest} on {day}, sir."]
    for n, f in enumerate(flights[:5], 1):
        cost = f"{f.get('price')} {f.get('currency') or ''}".strip() if f.get("price") else "price unavailable"
        took = f", {f['duration']}" if f.get("duration") else ""
        said.append(f"Option {n}: {f.get('airline') or 'Unknown airline'}, departing {f.get('departure') or '--:--'}, "
                    f"arriving {f.get('arrival') or '--:--'}{took}, {_stops_words(f.get('stops'))}, {cost}.")
    with_price = [f for f in flights if f.get("price")]
    if with_price:
        best = min(with_price, key=_price_number)
        said.append(f"The cheapest option is {best.get('airline')} at {best.get('price')} "
                    f"{best.get('currency') or ''}".rstrip() + ".")
    return " ".join(said)


def _report(flights: list, origin: str, dest: str, day: str, back: str | None, url: str) -> str:
    rows = ["Flight search", "", f"From:     {origin}", f"To:       {dest}", f"Leaving:  {day}"]
    if back:
        rows.append(f"Back:     {back}")
    rows += [f"Searched: {datetime.now():%Y-%m-%d %H:%M}", f"Page:     {url}", ""]
    for n, f in enumerate(flights, 1):
        rows += [f"{n}. {f.get('airline') or '?'}",
                 f"   {f.get('departure') or '?'} to {f.get('arrival') or '?'} ({f.get('duration') or '?'}), "
                 f"{_stops_words(f.get('stops'))}",
                 f"   {f.get('price') or '?'} {f.get('currency') or ''}".rstrip(), ""]
    if not flights:
        rows.append("No flights found.")
    return "\n".join(rows)


def _save_report(text: str, origin: str, dest: str) -> Path:
    desk = Path.home() / "Desktop"
    desk.mkdir(parents=True, exist_ok=True)
    out = desk / re.sub(r"\s+", "_", f"flights_{origin}_{dest}_{datetime.now():%Y%m%d_%H%M%S}.txt")
    out.write_text(text, encoding="utf-8")
    try:
        if sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(out)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-t", str(out)])
        else:
            subprocess.Popen(["xdg-open", str(out)])
    except Exception as e:
        print(f"[Flights] couldn't open the report ({e})")
    return out


def flight_finder(parameters: dict, player=None, speak=None) -> str:
    p = parameters or {}
    origin = str(p.get("origin") or "").strip()
    dest = str(p.get("destination") or "").strip()
    when = str(p.get("date") or "").strip()
    if not origin or not dest:
        return "Where from and where to, sir?"
    if not when:
        return "Which day are you flying, sir?"
    try:
        people = max(1, int(p.get("passengers") or 1))
    except (TypeError, ValueError):
        people = 1
    cabin = str(p.get("cabin") or "economy").strip().lower()
    cabin = cabin if cabin in CABINS else "economy"
    day = to_iso(when)
    back = to_iso(str(p["return_date"])) if str(p.get("return_date") or "").strip() else None

    if player:
        player.write_log(f"[Flights] {origin} to {dest} on {day}")
    if speak:
        speak(f"Searching flights from {origin} to {dest} on {day}, sir.")
    print(f"[Flights] {origin} -> {dest} {day}{' / ' + back if back else ''}, {cabin}, {people} passenger(s)")
    url = flights_url(origin, dest, day, back, people, cabin)
    try:
        page = _read_results_page(url)
        if not page:
            return "Google Flights didn't load, sir."
        if speak:
            speak("Reading the results, sir.")
        flights = _pick_flights(page, origin, dest, day)
        said = _say(flights, origin, dest, day)
        if speak:
            speak(said)
        if p.get("save") and flights:
            where = _save_report(_report(flights, origin, dest, day, back, url), origin, dest)
            said += f" Results saved to Desktop: {where}"
        return said
    except Exception as e:
        print(f"[Flights] failed: {e}")
        return f"I couldn't search flights, sir: {e}"
