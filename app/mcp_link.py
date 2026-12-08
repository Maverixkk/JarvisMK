"""b352 (Dec 6, owner: code mode "where you can connect mcp through", and Roblox Studio): a small MCP client.

MCP servers are programs that offer tools over stdin / stdout (JSON-RPC, one message per line). The list is in
config/mcp_servers.json:  {"servers": {"name": {"command": "...", "args": [...], "env": {...}}}}
Roblox Studio's own server (StudioMCP, through %LOCALAPPDATA%\\Roblox\\mcp.bat) is added by itself when it's
installed. Each server is started the first time it's used and kept running.

roblox_studio  - only while "Roblox Studio" is picked in Tools, or in Code mode.
mcp            - any connected server; only in Code mode.
"""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config" / "mcp_servers.json"
_procs: dict = {}
_lock = threading.Lock()


def servers() -> dict:
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8")).get("servers", {})
    except Exception:
        d = {}
    bat = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "mcp.bat"
    if "roblox" not in d and bat.exists():
        d["roblox"] = {"command": str(bat), "args": []}
    return d


class _Server:
    def __init__(self, name: str, spec: dict):
        cmd = [spec["command"]] + [str(a) for a in spec.get("args", [])]
        env = dict(os.environ, **{k: str(v) for k, v in (spec.get("env") or {}).items()})
        self.name = name
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  env=env, cwd=spec.get("cwd") or None, bufsize=0,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.n = 0
        self.lock = threading.Lock()
        self.tools = None
        r = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "JarvisMK", "version": "1"}}, timeout=40)
        if "error" in r:
            raise RuntimeError(f"{name} didn't start: {r['error']}")
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg: dict):
        self.p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.p.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float = 120) -> dict:
        with self.lock:
            self.n += 1
            mid = self.n
            self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
            box, done = {}, threading.Event()

            def read():
                try:
                    while True:
                        line = self.p.stdout.readline()
                        if not line:
                            box["error"] = "the server closed"
                            break
                        try:
                            msg = json.loads(line.decode("utf-8", "replace"))
                        except Exception:
                            continue
                        if msg.get("id") == mid and ("result" in msg or "error" in msg):
                            box.update(msg)
                            break
                        if "method" in msg and "id" in msg:         # a request from the server: say we can't
                            self._send({"jsonrpc": "2.0", "id": msg["id"],
                                        "error": {"code": -32601, "message": "not supported"}})
                finally:
                    done.set()
            threading.Thread(target=read, daemon=True).start()
            if not done.wait(timeout):
                try:
                    self.p.kill()                    # (its reader would steal the next answer: start fresh next time)
                except Exception:
                    pass
                return {"error": f"no answer in {timeout:.0f}s"}
            return box

    def alive(self) -> bool:
        return self.p.poll() is None


def _server(name: str) -> _Server:
    with _lock:
        s = _procs.get(name)
        if s is not None and s.alive():
            return s
        spec = servers().get(name)
        if not spec:
            raise RuntimeError(f"No MCP server called '{name}'. Connected: {', '.join(servers()) or 'none'}.")
        print(f"[MCP] starting {name}")
        s = _Server(name, spec)
        _procs[name] = s
        return s


def _text(result: dict) -> str:
    parts = []
    for c in (result or {}).get("content", []) or []:
        if c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif c.get("type") == "image":
            parts.append("(a picture)")
        else:
            parts.append(json.dumps(c)[:500])
    if not parts and "structuredContent" in (result or {}):
        parts.append(json.dumps(result["structuredContent"])[:6000])
    out = "\n".join(parts).strip() or "(done, nothing returned)"
    if (result or {}).get("isError"):
        out = "ERROR: " + out
    return out[:8000] + ("\n…(cut)" if len(out) > 8000 else "")


def list_tools(name: str) -> str:
    s = _server(name)
    r = s.request("tools/list", {}, timeout=40)
    if "error" in r:
        return f"ERROR: {r['error']}"
    s.tools = r["result"].get("tools", [])
    lines = []
    for t in s.tools:
        props = ", ".join((t.get("inputSchema") or {}).get("properties", {}).keys())
        lines.append(f"- {t['name']}({props}): {(t.get('description') or '').split(chr(10))[0][:140]}")
    return f"{name} tools:\n" + "\n".join(lines)


def call(name: str, tool: str, arguments: dict | None = None) -> str:
    s = _server(name)
    r = s.request("tools/call", {"name": tool, "arguments": arguments or {}}, timeout=300)
    if "error" in r:
        return f"ERROR: {r['error']}"
    return _text(r.get("result"))


def roblox_studio(action: str = "list_tools", tool: str = "", arguments: dict | None = None, **_) -> str:
    if "roblox" not in servers():
        return "Roblox Studio's MCP isn't installed (no Roblox\\mcp.bat). They need Roblox Studio installed."
    try:
        if action == "list_tools" or not tool:
            return list_tools("roblox")
        return call("roblox", tool, arguments if isinstance(arguments, dict) else {})
    except Exception as e:
        return f"ERROR: Roblox Studio didn't answer ({type(e).__name__}: {str(e)[:160]}). Is Studio open?"


def mcp(server: str = "", action: str = "list_tools", tool: str = "", arguments: dict | None = None, **_) -> str:
    if action == "servers" or not server:
        s = servers()
        return "Connected MCP servers: " + (", ".join(s) if s else "none yet") + \
            f". More can be added in {CONFIG}."
    try:
        if action == "list_tools" or not tool:
            return list_tools(server)
        return call(server, tool, arguments if isinstance(arguments, dict) else {})
    except Exception as e:
        return f"ERROR: {type(e).__name__}: {str(e)[:200]}"


TOOLS = {"roblox_studio": roblox_studio, "mcp": mcp}
DECLARATIONS = [
    {"name": "roblox_studio", "description": ("Work in their open Roblox Studio through its MCP server. "
     "action=list_tools shows what it can do (scripts, the game tree, Luau, play testing, assets); action=call runs "
     "one with arguments. Read before you change; test in play mode when it helps."),
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["list_tools", "call"]},
         "tool": {"type": "string", "description": "Studio tool name for action=call."},
         "arguments": {"type": "object", "description": "That tool's arguments."}}, "required": ["action"]}},
    {"name": "mcp", "description": ("Use a connected MCP server (Code mode). action=servers lists them, list_tools "
     "shows a server's tools, call runs one."),
     "parameters": {"type": "object", "properties": {
         "server": {"type": "string"}, "action": {"type": "string", "enum": ["servers", "list_tools", "call"]},
         "tool": {"type": "string"}, "arguments": {"type": "object"}}, "required": ["action"]}},
]
