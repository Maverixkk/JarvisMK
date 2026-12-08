"""DISCORD CHANGELOG (Nov 24, owner: "can i add like a jarvis bot for my server where it auto sends the whats new to
the discord" ... "i want the real whats new from the app" ... "set the changelog thing up so when i start using github
the discord starts working").

His Jarvis watches his GitHub repo's releases. Each new release is posted to his Discord #changelog through a webhook,
as "Jarvis", using the release's own What's New (the whats_new.json inside its update zip, the same words people see
on the card; the release notes text if there's no zip). Nothing happens until both a webhook and a repo are set.
Owner's copy only: settings live in config\\discord_changelog.json (config\\ never ships) and the tool is hidden in
every other copy. Releases that already exist when the repo is first set are not posted (only new ones).
"""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONF = BASE / "config" / "discord_changelog.json"     # {"webhook_secret": url, "role": id, "repo": "owner/name"}
                                                       #  (field named so secrets_guard treats the url as private)
POSTED = BASE / "config" / "discord_posted.json"       # {"posted": [release tags], "baseline": true}
REPO_RE = re.compile(r"(?:github\.com/)?([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")
CHECK_EVERY = 10 * 60                                  # seconds between looks at the repo (GitHub allows 60/hour)
URL_RE = re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+")
COLOR = 0xD9A441                                       # the card's amber headings
NAME = "Jarvis"


def _load(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(p: Path, d: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def webhook() -> str:
    u = str(_load(CONF).get("webhook_secret") or "").strip()
    return u if URL_RE.fullmatch(u) else ""


# ── what gets posted ──────────────────────────────────────────────────────────────────────────────────────────────
def entry_from_zip(path: Path) -> dict | None:
    """The What's New entry for this update, from inside its zip (falls back to the patch notes)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            vers = [n for n in names if n.endswith("files/VERSION.txt")]
            if not vers:
                return None
            root = vers[0][:-len("VERSION.txt")]
            version = z.read(vers[0]).decode("utf-8", "ignore").strip().split()[0]
            es = []
            if root + "whats_new.json" in names:
                d = json.loads(z.read(root + "whats_new.json").decode("utf-8", "ignore"))
                es = [e for e in d if isinstance(e, dict) and e.get("sections")] if isinstance(d, list) else []
            e = next((e for e in es if e.get("id") == f"v{version}"), es[0] if es else None)
            if e:
                return {"version": version, **e}
            for cand in (root + "CHANGES.txt", root.rsplit("files/", 1)[0] + "CHANGES.txt"):
                if cand in names:
                    notes = z.read(cand).decode("utf-8", "ignore").strip()
                    if notes:
                        return {"version": version, "title": f"Jarvis {version}", "date": time.strftime("%B %d, %Y"),
                                "intro": "", "sections": [{"head": "", "body": notes}]}
    except Exception as ex:
        print(f"[Discord changelog] couldn't read {path.name}: {ex}")
    return None


def messages(entry: dict, role: str = "") -> list[dict]:
    """Webhook bodies: one embed per ~3,900 characters, at most ~5,500 characters per message (Discord's limits are
    4,096 per embed and 6,000 per message)."""
    blocks = [entry["intro"]] if entry.get("intro") else []
    for s in entry.get("sections", []):
        head, body = str(s.get("head") or "").strip(), str(s.get("body") or "").strip()
        if s.get("group"):
            blocks.append(f"__{s['group']}__")
        elif body:
            blocks.append((f"**{head}**\n" if head else "") + body)
    chunks, cur = [], ""
    for b in blocks:
        b = b if len(b) <= 3900 else b[:3897] + "..."
        if cur and len(cur) + 2 + len(b) > 3900:
            chunks.append(cur)
            cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        chunks.append(cur)
    title = entry.get("title") or f"Jarvis {entry.get('version', '')}".strip()
    embeds = []
    for i, c in enumerate(chunks or ["Bug fixes."]):
        em = {"description": c, "color": COLOR}
        if i == 0:
            em["title"] = title[:250]
        embeds.append(em)
    if entry.get("date"):
        embeds[-1]["footer"] = {"text": str(entry["date"])[:200]}
    out, cur, size = [], [], 0
    for em in embeds:
        n = len(em["description"]) + len(em.get("title", "")) + 200
        if cur and size + n > 5500:
            out.append(cur)
            cur, size = [], 0
        cur.append(em)
        size += n
    out.append(cur)
    bodies = [{"username": NAME, "embeds": e, "allowed_mentions": {"parse": []}} for e in out]
    if role:
        bodies[0]["content"] = f"<@&{role}>"
        bodies[0]["allowed_mentions"] = {"parse": [], "roles": [role]}
    return bodies


def _send(url: str, body: dict):
    req = urllib.request.Request(url + "?wait=true", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "Jarvis-Changelog/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
            return
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:              # rate limited: wait what Discord says, then again
                try:
                    wait = float(json.loads(e.read().decode()).get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(min(wait, 10))
                continue
            raise


def repo() -> str:
    m = REPO_RE.search(str(_load(CONF).get("repo") or "").strip())
    return m.group(1) if m else ""


def _gh(path: str):
    req = urllib.request.Request(f"https://api.github.com/repos/{repo()}{path}",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "Jarvis-Changelog/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def releases() -> list:
    """Published, non-pre-releases, newest first."""
    return [r for r in (_gh("/releases?per_page=10") or [])
            if isinstance(r, dict) and not r.get("draft") and not r.get("prerelease") and r.get("tag_name")]


def entry_from_release(rel: dict) -> dict:
    """The What's New for a release: from the update zip attached to it, else from its notes text."""
    for a in rel.get("assets") or []:
        if str(a.get("name", "")).lower().endswith(".zip") and a.get("browser_download_url"):
            try:
                req = urllib.request.Request(a["browser_download_url"], headers={"User-Agent": "Jarvis-Changelog/1.0"})
                with urllib.request.urlopen(req, timeout=120) as r, tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "u.zip"
                    p.write_bytes(r.read())
                    e = entry_from_zip(p)
                if e:
                    return e
            except Exception as ex:
                print(f"[Discord changelog] couldn't read {a.get('name')}: {ex}")
    body = re.sub(r"(?m)^#{1,6}\s*(.+?)\s*#*$", r"**\1**", str(rel.get("body") or "").strip())   # headings -> bold
    try:
        date = time.strftime("%B %d, %Y", time.strptime(rel.get("published_at", "")[:10], "%Y-%m-%d"))
    except Exception:
        date = ""
    return {"version": rel["tag_name"], "title": rel.get("name") or rel["tag_name"], "date": date, "intro": "",
            "sections": [{"head": "", "body": body or "Bug fixes."}]}


def post_release(rel: dict) -> str:
    url = webhook()
    if not url:
        return ""
    entry = entry_from_release(rel)
    role = re.sub(r"\D", "", str(_load(CONF).get("role") or ""))
    try:
        for body in messages(entry, role):
            _send(url, body)
    except urllib.error.HTTPError as e:
        why = "the webhook was deleted" if e.code in (401, 404) else f"Discord said {e.code}"
        print(f"[Discord changelog] post failed: {e.code}")
        return f"Couldn't post {rel['tag_name']} to Discord ({why})."
    except Exception as e:
        print(f"[Discord changelog] post failed: {e}")
        return f"Couldn't post {rel['tag_name']} to Discord ({str(e)[:80]})."
    d = _load(POSTED)
    posted = d.get("posted", [])
    if rel["tag_name"] not in posted:
        d["posted"] = ([rel["tag_name"]] + posted)[:50]
        _save(POSTED, d)
    print(f"[Discord changelog] posted {rel['tag_name']}")
    return f"Posted {rel['tag_name']}'s What's New to Discord."


def check_new() -> list[str]:
    """Post every release not posted yet (oldest first). The first look only remembers what's already there."""
    if not (webhook() and repo()):
        return []
    rels = releases()
    d = _load(POSTED)
    if not d.get("baseline"):
        _save(POSTED, {"posted": [r["tag_name"] for r in rels][:50], "baseline": True, "repo": repo()})
        return []
    posted = set(d.get("posted", []))
    return [post_release(r) for r in reversed(rels) if r["tag_name"] not in posted]


_notify = [None]


def start(notify=None):
    """Owner: look at the repo every few minutes (does nothing until a webhook and a repo are set)."""
    _notify[0] = notify

    def loop():
        time.sleep(90)
        while True:
            try:
                for line in check_new():
                    if line and line.startswith("Couldn't") and _notify[0]:
                        _notify[0](line)
            except Exception as e:
                print(f"[Discord changelog] {str(e)[:150]}")
            time.sleep(CHECK_EVERY)
    threading.Thread(target=loop, daemon=True, name="discord-changelog").start()


# ── the AI's tool ─────────────────────────────────────────────────────────────────────────────────────────────────
def discord_changelog(action: str = "status", webhook_url: str = "", role_id: str = "", repo_name: str = "", **_) -> str:
    action = (action or "status").lower()
    conf = _load(CONF)
    if action == "set":
        if webhook_url:
            m = URL_RE.search(webhook_url.strip())
            if not m:
                return "That isn't a Discord webhook link (it should start with https://discord.com/api/webhooks/)."
            conf["webhook_secret"] = m.group(0)
        if role_id:
            conf["role"] = "" if role_id.lower() in ("none", "off", "no", "0") else re.sub(r"\D", "", role_id)
        if repo_name:
            m = REPO_RE.search(repo_name.strip())
            if not m:
                return "That doesn't look like a GitHub repo (owner/name, or its github.com link)."
            if m.group(1) != conf.get("repo"):
                conf["repo"] = m.group(1)
                _save(POSTED, {"posted": [], "baseline": False})      # (a new repo: start fresh)
        _save(CONF, conf)
        need = [x for x, ok in (("the channel's webhook link", conf.get("webhook_secret")),
                                ("the GitHub repo", conf.get("repo"))) if not ok]
        if need:
            return "Saved. Still needed before anything posts: " + " and ".join(need) + "."
        return ("Saved. Every new release on " + conf["repo"] + " will be posted to Discord"
                + (" with the role pinged" if conf.get("role") else "") + ". Say 'post the latest release to Discord' to try it.")
    if action == "off":
        conf.pop("webhook_secret", None)
        _save(CONF, conf)
        return "Releases won't be posted to Discord any more."
    if action == "post":
        if not webhook():
            return "There's no Discord webhook set yet. Give me the channel's webhook link first."
        if not repo():
            return "There's no GitHub repo set yet."
        try:
            rels = releases()
        except Exception as e:
            return f"Couldn't reach GitHub ({str(e)[:80]})."
        return post_release(rels[0]) if rels else f"{repo()} has no releases yet."
    if not webhook() or not repo():
        missing = " and ".join(x for x, ok in (("webhook", webhook()), ("repo", repo())) if not ok)
        return f"Discord changelog is waiting: no {missing} set."
    posted = _load(POSTED).get("posted", [])
    return (f"New releases on {repo()} are posted to Discord" + (", with a role ping" if conf.get("role") else "")
            + (f". Last posted: {posted[0]}." if posted else ". Nothing posted yet."))


TOOLS = {"discord_changelog": discord_changelog}

DECLARATIONS = [{
    "name": "discord_changelog",
    "description": ("Owner only. Posts each new GitHub release's What's New to the owner's Discord server (#changelog) "
                    "through a channel webhook, as Jarvis. set = save the webhook link, the GitHub repo (owner/name or "
                    "link) and optionally a role ID to ping ('none' stops pinging); post = post the latest release now "
                    "(also a test); status; off = stop posting. Never read the webhook link back."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "set | post | status | off"},
        "webhook_url": {"type": "string", "description": "for set: the Discord webhook link"},
        "role_id": {"type": "string", "description": "for set: a role ID to ping, or 'none'"},
        "repo_name": {"type": "string", "description": "for set: the GitHub repo, owner/name or its link"}}, "required": ["action"]},
}]
