"""Smart home: lights and plugs from whichever brands the user connected — several at once is fine.

Brands (keys live in config/api_keys.json, entered in the "Connect accounts" window, Smart home card):
    Govee            govee_api_key         Govee Home app: Profile -> Settings -> Apply for API Key
    Smart Life/Tuya  tuya_access_id, tuya_access_secret, tuya_region
                                           iot.tuya.com cloud project linked to the Smart Life / Tuya app
    Philips Hue      hue_bridge_ip, hue_username   (press the bridge button, then Connect — on this network)
    LIFX             lifx_token            cloud.lifx.com -> Personal access tokens
    TP-Link Kasa     kasa_enabled (+ kasa_username / kasa_password for newer devices)   found on this network
The rest of Jarvis only uses: devices(), connected(), brands(), color_lights(), set_rgb(), read_state(), restore().
"""
import difflib
import hashlib
import hmac
import json
import re
import threading
import time
import uuid
import colorsys
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
CFG = BASE_DIR / "config" / "api_keys.json"
CACHE = BASE_DIR / "config" / "smart_home_devices.json"
GOVEE = "https://openapi.api.govee.com/router/api/v1"
TUYA_REGIONS = {
    "us": "https://openapi.tuyaus.com", "western america": "https://openapi.tuyaus.com",
    "us-e": "https://openapi-ueaz.tuyaus.com", "eastern america": "https://openapi-ueaz.tuyaus.com",
    "eu": "https://openapi.tuyaeu.com", "central europe": "https://openapi.tuyaeu.com",
    "eu-w": "https://openapi-weaz.tuyaeu.com", "western europe": "https://openapi-weaz.tuyaeu.com",
    "in": "https://openapi.tuyain.com", "india": "https://openapi.tuyain.com",
    "cn": "https://openapi.tuyacn.com", "china": "https://openapi.tuyacn.com",
}
COLORS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255), "white": (255, 255, 255),
          "warm white": (255, 180, 107), "yellow": (255, 220, 0), "orange": (255, 120, 0), "purple": (150, 0, 255),
          "pink": (255, 60, 180), "cyan": (0, 255, 255), "teal": (0, 160, 140), "magenta": (255, 0, 255),
          "lime": (120, 255, 0), "gold": (255, 180, 0), "violet": (140, 60, 255), "indigo": (75, 0, 200),
          "turquoise": (64, 224, 208), "lavender": (180, 140, 255), "crimson": (220, 20, 60), "amber": (255, 150, 0)}
BRANDS = {"govee": "Govee", "tuya": "Smart Life / Tuya", "hue": "Philips Hue", "lifx": "LIFX", "kasa": "TP-Link Kasa"}
_lock = threading.Lock()
_tuya_token = {"token": "", "expires": 0}


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


# ── Govee ────────────────────────────────────────────────────────────────────
def _govee_headers():
    key = _cfg().get("govee_api_key")
    if not key:
        raise RuntimeError("Govee isn't connected yet (no API key). Say 'connect accounts' to set it up.")
    return {"Govee-API-Key": key, "Content-Type": "application/json"}


def govee_devices() -> list[dict]:
    r = requests.get(f"{GOVEE}/user/devices", headers=_govee_headers(), timeout=10)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != 200:
        raise RuntimeError(f"Govee: {j.get('message') or j}")
    out = []
    for d in j.get("data", []):
        caps = {c.get("instance"): c for c in d.get("capabilities", [])}
        out.append({"brand": "govee", "id": d["device"], "sku": d["sku"],
                    "name": d.get("deviceName") or d["sku"], "kind": "light" if "light" in d.get("type", "light") else "plug",
                    "caps": sorted(caps)})
    return out


def _govee_control(dev: dict, ctype: str, instance: str, value):
    body = {"requestId": str(uuid.uuid4()),
            "payload": {"sku": dev["sku"], "device": dev["id"],
                        "capability": {"type": ctype, "instance": instance, "value": value}}}
    r = requests.post(f"{GOVEE}/device/control", headers=_govee_headers(), json=body, timeout=10)
    if r.status_code == 429:
        time.sleep(0.6)
        r = requests.post(f"{GOVEE}/device/control", headers=_govee_headers(), json=body, timeout=10)
    r.raise_for_status()
    j = r.json()
    if j.get("code") not in (200, None):
        raise RuntimeError(f"Govee: {j.get('message') or j}")


# ── Tuya / Smart Life ────────────────────────────────────────────────────────
def _tuya_base() -> str:
    region = (_cfg().get("tuya_region") or "us").lower()
    return TUYA_REGIONS.get(region, region if region.startswith("http") else TUYA_REGIONS["us"])


def _tuya_sign(method: str, path: str, body: str, token: str, t: str) -> str:
    cfg = _cfg()
    content_hash = hashlib.sha256(body.encode()).hexdigest()
    string_to_sign = f"{method}\n{content_hash}\n\n{path}"
    message = cfg["tuya_access_id"] + token + t + string_to_sign
    return hmac.new(cfg["tuya_access_secret"].encode(), message.encode(), hashlib.sha256).hexdigest().upper()


def _tuya_request(method: str, path: str, body: dict | None = None, auth: bool = True):
    cfg = _cfg()
    if not (cfg.get("tuya_access_id") and cfg.get("tuya_access_secret")):
        raise RuntimeError("Smart Life isn't connected yet (no Tuya access ID/secret). Say 'connect accounts' to set it up.")
    token = _tuya_get_token() if auth else ""
    payload = json.dumps(body, separators=(",", ":")) if body is not None else ""
    # signature uses the path with its query string sorted by key
    if "?" in path:
        p, q = path.split("?", 1)
        q = "&".join(sorted(q.split("&")))
        path = f"{p}?{q}"
    t = str(int(time.time() * 1000))
    headers = {"client_id": cfg["tuya_access_id"], "sign": _tuya_sign(method, path, payload, token, t),
               "t": t, "sign_method": "HMAC-SHA256", "lang": "en", "Content-Type": "application/json"}
    if token:
        headers["access_token"] = token
    r = requests.request(method, _tuya_base() + path, headers=headers, data=payload or None, timeout=10)
    j = r.json()
    if not j.get("success"):
        if auth and str(j.get("code")) in ("1010", "1011", "1012"):        # token expired/invalid: once more
            _tuya_token["expires"] = 0
            return _tuya_request(method, path, body, auth)
        raise RuntimeError(f"Smart Life: {j.get('msg') or j}")
    return j.get("result")


def _tuya_get_token() -> str:
    with _lock:
        if _tuya_token["token"] and time.time() < _tuya_token["expires"] - 60:
            return _tuya_token["token"]
        res = _tuya_request("GET", "/v1.0/token?grant_type=1", auth=False)
        _tuya_token.update(token=res["access_token"], expires=time.time() + int(res.get("expire_time", 3600)))
        return _tuya_token["token"]


_TUYA_LIGHTS = {"dj", "dd", "fwd", "dc", "xdd", "gyd", "tgq", "tgkg"}


def tuya_devices() -> list[dict]:
    items = []
    try:
        res = _tuya_request("GET", "/v1.0/iot-01/associated-users/devices?size=100")
        items = res.get("devices", []) if isinstance(res, dict) else res or []
    except RuntimeError as e:
        print(f"[Smart home] Tuya device list (v1) failed: {e}; trying v2")
    if not items:
        res = _tuya_request("GET", "/v2.0/cloud/thing/device?page_size=20")
        items = res if isinstance(res, list) else (res or {}).get("list", [])
    out = []
    for d in items:
        status = {s.get("code"): s.get("value") for s in d.get("status", []) or []}
        switch = next((c for c in status if c in ("switch_led", "switch_1", "switch")), None) or \
            next((c for c in status if c.startswith("switch")), None) or "switch_1"
        out.append({"brand": "tuya", "id": d.get("id"), "name": d.get("name") or d.get("customName") or d.get("id"),
                    "kind": "light" if d.get("category") in _TUYA_LIGHTS else "switch",
                    "switch_code": switch, "codes": sorted(status), "online": d.get("online", True)})
    return out


def _tuya_command(dev: dict, commands: list[dict]):
    try:
        _tuya_request("POST", f"/v1.0/devices/{dev['id']}/commands", {"commands": commands})
    except RuntimeError:
        _tuya_request("POST", f"/v1.0/iot-03/devices/{dev['id']}/commands", {"commands": commands})


# ── Philips Hue (the bridge on this network, its local API) ─────────────────────
def _hue_base() -> str:
    c = _cfg()
    if not (c.get("hue_bridge_ip") and c.get("hue_username")):
        raise RuntimeError("Philips Hue isn't connected yet. Say 'connect accounts' to set it up.")
    return f"http://{c['hue_bridge_ip']}/api/{c['hue_username']}"


def hue_pair(ip: str = "") -> dict:
    """Find the bridge (or use the IP given) and get a key. The bridge's round button must have been pressed
    in the last 30 seconds. Returns {"hue_bridge_ip", "hue_username"} to save."""
    ip = (ip or "").strip()
    if not ip:
        r = requests.get("https://discovery.meethue.com", timeout=8)
        found = r.json() if r.ok else []
        if not found:
            raise RuntimeError("couldn't find a Hue Bridge on this network (type its IP address instead)")
        ip = found[0].get("internalipaddress")
    r = requests.post(f"http://{ip}/api", json={"devicetype": "jarvis#pc"}, timeout=8)
    res = (r.json() or [{}])[0]
    if "error" in res:
        if res["error"].get("type") == 101:
            raise RuntimeError("press the round button on top of the Hue Bridge, then click Connect again "
                               "within 30 seconds")
        raise RuntimeError(res["error"].get("description") or "the bridge said no")
    return {"hue_bridge_ip": ip, "hue_username": res["success"]["username"]}


def hue_devices() -> list[dict]:
    r = requests.get(_hue_base() + "/lights", timeout=6)
    data = r.json()
    if isinstance(data, list) and data and "error" in data[0]:
        raise RuntimeError(data[0]["error"].get("description") or "bridge error")
    out = []
    for lid, d in (data or {}).items():
        typ = (d.get("type") or "").lower()
        out.append({"brand": "hue", "id": lid, "name": d.get("name") or f"Hue {lid}",
                    "kind": "plug" if "plug" in typ or "on/off" in typ else "light",
                    "color": "color" in typ})
    return out


def _hue_set(dev: dict, body: dict):
    r = requests.put(f"{_hue_base()}/lights/{dev['id']}/state", json=body, timeout=6)
    res = r.json()
    if isinstance(res, list) and res and "error" in res[0]:
        raise RuntimeError(res[0]["error"].get("description") or "bridge error")


def _rgb_to_xy(rgb):
    def lin(c):
        c = c / 255
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92
    r, g, b = (lin(c) for c in rgb)
    x = r * 0.664511 + g * 0.154324 + b * 0.162028
    y = r * 0.283881 + g * 0.668433 + b * 0.047685
    z = r * 0.000088 + g * 0.072310 + b * 0.986039
    s = x + y + z
    return [round(x / s, 4), round(y / s, 4)] if s else [0.3227, 0.329]


# ── LIFX (cloud API) ─────────────────────────────────────────────────────────
LIFX = "https://api.lifx.com/v1"


def _lifx_headers():
    tok = _cfg().get("lifx_token")
    if not tok:
        raise RuntimeError("LIFX isn't connected yet (no token). Say 'connect accounts' to set it up.")
    return {"Authorization": f"Bearer {tok}"}


def lifx_devices() -> list[dict]:
    r = requests.get(f"{LIFX}/lights/all", headers=_lifx_headers(), timeout=8)
    if r.status_code == 401:
        raise RuntimeError("LIFX didn't accept the token")
    r.raise_for_status()
    return [{"brand": "lifx", "id": d["id"], "name": d.get("label") or d["id"], "kind": "light",
             "color": bool(((d.get("product") or {}).get("capabilities") or {}).get("has_color", True))}
            for d in r.json()]


def _lifx_set(dev: dict, body: dict):
    r = requests.put(f"{LIFX}/lights/id:{dev['id']}/state", headers=_lifx_headers(), json=body, timeout=8)
    if r.status_code >= 400:
        raise RuntimeError(f"LIFX: {r.text[:100]}")


# ── TP-Link Kasa / Tapo (on this network, via python-kasa) ─────────────────────
def _kasa():
    try:
        import kasa
        return kasa
    except ImportError:
        pass
    import importlib
    importlib.invalidate_caches()                      # (added while Jarvis was running, from Connect accounts)
    try:
        import kasa
        return kasa
    except ImportError:
        raise RuntimeError("TP-Link needs one extra part — click Test in Connect accounts to add it")


def _kasa_login() -> dict:
    c = _cfg()
    return {"username": c.get("kasa_username") or None, "password": c.get("kasa_password") or None}


def _has_hsv(light) -> bool:
    try:
        return bool(light.has_feature("hsv"))
    except Exception:
        return bool(getattr(light, "is_color", False))


def _run(coro):
    import asyncio
    return asyncio.run(coro)


def kasa_devices() -> list[dict]:
    kasa = _kasa()

    async def go():
        found = await kasa.Discover.discover(discovery_timeout=4, **_kasa_login())
        out = []
        for host, dev in found.items():
            try:
                await dev.update()
                light = kasa.Module.Light in dev.modules
                out.append({"brand": "kasa", "id": host, "name": dev.alias or host, "kind": "light" if light else "plug",
                            "color": bool(light and _has_hsv(dev.modules[kasa.Module.Light]))})
            except Exception as e:
                print(f"[Smart home] TP-Link {host}: {e}")
            finally:
                try:
                    await dev.disconnect()
                except Exception:
                    pass
        return out
    return _run(go())


def _kasa_do(dev: dict, what: str, value=None):
    kasa = _kasa()

    async def go():
        d = await kasa.Discover.discover_single(dev["id"], **_kasa_login())
        if d is None:
            raise RuntimeError("not found on the network")
        try:
            await d.update()
            light = d.modules.get(kasa.Module.Light)
            if what == "on":
                await d.turn_on()
            elif what == "off":
                await d.turn_off()
            elif what == "brightness" and light:
                await light.set_brightness(int(value))
            elif what == "hsv" and light:
                await light.set_hsv(*value)
            elif what == "state":
                st = {"power": 1 if d.is_on else 0}
                if light:
                    st["brightness"] = getattr(light, "brightness", None)
                    if _has_hsv(light):
                        st["hsv"] = tuple(light.hsv)
                return st
            else:
                raise RuntimeError("can't do that")
        finally:
            try:
                await d.disconnect()
            except Exception:
                pass
    return _run(go())


# ── which brands are set up ──────────────────────────────────────────────────
def brands(cfg: dict | None = None) -> list[str]:
    c = cfg if cfg is not None else _cfg()
    out = []
    if c.get("govee_api_key"):
        out.append("govee")
    if c.get("tuya_access_id") and c.get("tuya_access_secret"):
        out.append("tuya")
    if c.get("hue_bridge_ip") and c.get("hue_username"):
        out.append("hue")
    if c.get("lifx_token"):
        out.append("lifx")
    if c.get("kasa_enabled"):
        out.append("kasa")
    return out


def connected(cfg: dict | None = None) -> bool:
    return bool(brands(cfg))


_LISTERS = {"govee": lambda: govee_devices(), "tuya": lambda: tuya_devices(), "hue": lambda: hue_devices(),
            "lifx": lambda: lifx_devices(), "kasa": lambda: kasa_devices()}


# ── device list (cached) ─────────────────────────────────────────────────────
def devices(refresh: bool = False) -> list[dict]:
    if not refresh and time.time() - _empty["at"] < 600:
        return []
    if not refresh:
        try:
            data = json.loads(CACHE.read_text(encoding="utf-8"))
            if time.time() - data.get("at", 0) < 6 * 3600 and data.get("devices"):
                return data["devices"]
        except Exception:
            pass
    found, errors = [], []
    for brand in brands():
        try:
            found += _LISTERS[brand]()
        except Exception as e:
            errors.append(f"{BRANDS[brand]}: {e}")
    for e in errors:
        print(f"[Smart home] {e}")
    if found:
        CACHE.write_text(json.dumps({"at": time.time(), "devices": found}, indent=1), encoding="utf-8")
    elif errors:
        raise RuntimeError("; ".join(errors))
    else:
        _empty["at"] = time.time()                     # nothing set up: don't ask again for 10 minutes
    return found


_empty = {"at": 0.0}


def _match(target: str) -> list[dict]:
    """'bedroom light' -> that device; 'lights' / 'all lights' -> every light; 'everything' -> all."""
    devs = devices()
    t = _norm(target)
    if not devs:
        return []
    if t in ("", "all", "everything", "all devices", "everything in my room", "all switches and lights"):
        return devs
    if t in ("lights", "the lights", "all lights", "all the lights", "my lights", "light", "the light",
             "leds", "led lights", "govee", "govee lights", "my govee lights", "hue", "hue lights", "my hue lights",
             "lifx", "lifx lights", "kasa", "smart lights", "my smart lights"):
        lights = [d for d in devs if d["kind"] == "light" or d["brand"] == "govee" or "light" in _norm(d["name"])]
        return lights or devs
    if t in ("switches", "all switches", "my switches", "plugs", "smart plugs"):
        return [d for d in devs if d["kind"] != "light"]
    names = {_norm(d["name"]): d for d in devs}
    if t in names:
        return [names[t]]
    if len(t) < 3 or t in ("it", "this", "that", "them", "music", "volume", "pc", "computer", "screen"):
        return []
    contains = [d for n, d in names.items()
                if re.search(rf"\b{re.escape(t)}\b", n) or re.search(rf"\b{re.escape(n)}\b", t)]
    if contains:
        return contains
    words = set(t.split()) - {"the", "my", "light", "lights", "lamp", "switch"}
    by_word = [d for n, d in names.items() if words and words & set(n.split())]
    if by_word:
        return by_word
    close = difflib.get_close_matches(t, list(names), n=1, cutoff=0.55)
    return [names[close[0]]] if close else []


def _rgb(color: str):
    c = _norm(color)
    if c in COLORS:
        return COLORS[c]
    m = re.fullmatch(r"#?([0-9a-f]{6})", c.replace(" ", ""))
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    close = difflib.get_close_matches(c, list(COLORS), n=1, cutoff=0.6)
    return COLORS[close[0]] if close else None


# ── one light / plug, any brand ──────────────────────────────────────────────
def _on_off(d: dict, on: bool):
    b = d["brand"]
    if b == "govee":
        _govee_control(d, "devices.capabilities.on_off", "powerSwitch", 1 if on else 0)
    elif b == "tuya":
        _tuya_command(d, [{"code": d.get("switch_code", "switch_1"), "value": on}])
    elif b == "hue":
        _hue_set(d, {"on": on})
    elif b == "lifx":
        _lifx_set(d, {"power": "on" if on else "off"})
    elif b == "kasa":
        _kasa_do(d, "on" if on else "off")


def _brightness(d: dict, level: int) -> bool:
    b = d["brand"]
    if b == "govee":
        _govee_control(d, "devices.capabilities.range", "brightness", level)
    elif b == "tuya":
        codes = d.get("codes", [])
        if "bright_value_v2" not in codes and "bright_value" not in codes:
            return False
        code = "bright_value_v2" if "bright_value_v2" in codes else "bright_value"
        scale = 1000 if code.endswith("v2") else 255
        _tuya_command(d, [{"code": code, "value": max(10, int(level / 100 * scale))}])
    elif b == "hue":
        if d.get("kind") != "light":
            return False
        _hue_set(d, {"on": True, "bri": max(1, round(level * 254 / 100))})
    elif b == "lifx":
        _lifx_set(d, {"power": "on", "brightness": level / 100})
    elif b == "kasa":
        if d.get("kind") != "light":
            return False
        _kasa_do(d, "brightness", level)
    return True


def set_rgb(d: dict, rgb) -> bool:
    """Colour one light. False if it can't do colour."""
    b = d["brand"]
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if b == "govee":
        _govee_control(d, "devices.capabilities.color_setting", "colorRgb", (rgb[0] << 16) | (rgb[1] << 8) | rgb[2])
    elif b == "tuya":
        codes = d.get("codes", [])
        code = "colour_data_v2" if "colour_data_v2" in codes else ("colour_data" if "colour_data" in codes else "")
        if not code:
            return False
        top = 1000 if code.endswith("v2") else 255
        _tuya_command(d, [{"code": "work_mode", "value": "colour"},
                          {"code": code, "value": {"h": round(h * 360), "s": round(s * top), "v": max(10, round(v * top))}}])
    elif b == "hue":
        if not d.get("color"):
            return False
        _hue_set(d, {"on": True, "xy": _rgb_to_xy(rgb)})
    elif b == "lifx":
        if not d.get("color"):
            return False
        _lifx_set(d, {"power": "on", "color": f"rgb:{rgb[0]},{rgb[1]},{rgb[2]}"})
    elif b == "kasa":
        if not d.get("color"):
            return False
        _kasa_do(d, "hsv", (round(h * 360), round(s * 100), max(1, round(v * 100))))
    else:
        return False
    return True


def color_lights() -> list[dict]:
    """Every connected light that can change colour (for the light effects)."""
    try:
        devs = devices()
    except Exception:
        return []
    return [d for d in devs if (d["brand"] == "govee" and (d.get("kind") == "light" or "light" in _norm(d["name"])))
            or (d["brand"] != "govee" and d.get("kind") == "light" and d.get("color", d["brand"] == "tuya"))]


def read_state(d: dict) -> dict | None:
    """How a light looks right now, so it can be put back (best effort). {'power': 0/1, ...}"""
    b = d["brand"]
    try:
        if b == "govee":
            r = requests.post(f"{GOVEE}/device/state", headers=_govee_headers(), timeout=6, json={
                "requestId": uuid.uuid4().hex, "payload": {"sku": d["sku"], "device": d["id"]}})
            out = {}
            for c in r.json().get("payload", {}).get("capabilities", []):
                inst, val = c.get("instance"), (c.get("state") or {}).get("value")
                if inst in ("powerSwitch", "brightness", "colorRgb", "colorTemperatureK"):
                    out["power" if inst == "powerSwitch" else inst] = val
            return out or None
        if b == "hue":
            s = requests.get(f"{_hue_base()}/lights/{d['id']}", timeout=6).json().get("state", {})
            out = {"power": 1 if s.get("on") else 0, "bri": s.get("bri")}
            if s.get("colormode") == "ct" and s.get("ct"):
                out["ct"] = s["ct"]
            elif s.get("xy"):
                out["xy"] = s["xy"]
            return out
        if b == "lifx":
            r = requests.get(f"{LIFX}/lights/id:{d['id']}", headers=_lifx_headers(), timeout=8).json()[0]
            c = r.get("color") or {}
            return {"power": 1 if r.get("power") == "on" else 0, "brightness": r.get("brightness"),
                    "color": f"hue:{c.get('hue', 0)} saturation:{c.get('saturation', 0)} kelvin:{c.get('kelvin', 3500)}"}
        if b == "kasa":
            return _kasa_do(d, "state")
    except Exception as e:
        print(f"[Smart home] couldn't read {d.get('name')}: {e}")
    return None


def restore(d: dict, st: dict):
    """Put a light back the way read_state() saw it."""
    b = d["brand"]
    if b == "govee":
        k = st.get("colorTemperatureK")
        if k:
            _govee_control(d, "devices.capabilities.color_setting", "colorTemperatureK", k)
        elif st.get("colorRgb") is not None:
            _govee_control(d, "devices.capabilities.color_setting", "colorRgb", st["colorRgb"])
        if st.get("brightness") is not None:
            _govee_control(d, "devices.capabilities.range", "brightness", st["brightness"])
    elif b == "hue":
        body = {k: st[k] for k in ("bri", "ct", "xy") if st.get(k) is not None}
        if body:
            _hue_set(d, body)
    elif b == "lifx":
        body = {k: st[k] for k in ("brightness", "color") if st.get(k) is not None}
        if body:
            _lifx_set(d, body)
    elif b == "kasa":
        if st.get("hsv"):
            _kasa_do(d, "hsv", st["hsv"])
        elif st.get("brightness"):
            _kasa_do(d, "brightness", st["brightness"])


def _not_connected() -> str:
    return ("No smart lights are connected yet. They can add theirs in Connect accounts (Govee, Smart Life / Tuya, "
            "Philips Hue, LIFX or TP-Link Kasa).")


# ── the tool ─────────────────────────────────────────────────────────────────
def smart_home(action: str = "list", device: str = "", value: str = "", **_):
    action = (action or "list").lower()
    if not connected():
        return _not_connected()
    if action in ("list", "devices", "refresh"):
        devs = devices(refresh=True)
        if not devs:
            return "No devices found on the connected account(s)."
        return "Devices: " + "; ".join(f"{d['name']} ({BRANDS.get(d['brand'], d['brand'])} {d['kind']})" for d in devs)
    try:
        all_devs = devices()
    except Exception as e:
        return f"Couldn't reach the lights: {str(e)[:100]}"
    if not all_devs:
        return "No smart-home devices are set up: the connected account(s) have no devices on them."
    targets = _match(device)
    if not targets:
        names = ", ".join(d["name"] for d in all_devs) or "none"
        return f"I couldn't find a device called '{device}'. Your devices: {names}."
    done, failed = [], []
    for d in targets:
        try:
            if action in ("on", "off"):
                _on_off(d, action == "on")
            elif action == "brightness":
                level = max(1, min(100, int(re.sub(r"\D", "", str(value)) or 50)))
                if not _brightness(d, level):
                    failed.append(f"{d['name']} (can't dim)")
                    continue
            elif action == "color":
                rgb = _rgb(value)
                if rgb is None:
                    return f"I don't know the colour '{value}'."
                if not set_rgb(d, rgb):
                    failed.append(f"{d['name']} (no colour)")
                    continue
            else:
                return f"Unknown smart home action '{action}'."
            done.append(d["name"])
        except Exception as e:
            failed.append(f"{d['name']} ({str(e)[:80]})")
    what = {"on": "on", "off": "off", "brightness": f"at {value}%", "color": f"{value}"}.get(action, action)
    msg = ""
    if done:
        msg = f"{', '.join(done)} {'is' if len(done) == 1 else 'are'} {what}."
    if failed:
        msg += f" Couldn't do: {', '.join(failed)}."
    return msg.strip()


TOOLS = {"smart_home": smart_home}
DECLARATIONS = [{
    "name": "smart_home",
    "description": ("Control the user's smart lights and plugs (whichever brands they connected): turn on/off, set brightness, set colour, or list them. "
                    "device = a light's name ('bedroom strip', 'desk lamp'), or 'lights' for all of them."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off | brightness | color | list"},
        "device": {"type": "string", "description": "Device name, 'lights', or 'everything'"},
        "value": {"type": "string", "description": "brightness 1-100, or a colour name / hex for color"}},
        "required": ["action"]},
}]
