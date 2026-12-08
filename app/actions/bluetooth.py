"""Connect / disconnect / reconnect Bluetooth headphones and speakers (AirPods etc.) — instantly, no Settings
window, no mouse.

How: every Bluetooth audio device shows up in Windows as sound endpoints ("Headphones (AirPods)").
Behind each one is the Bluetooth audio driver, which accepts two one-shot commands — "reconnect" and
"disconnect" (KSPROPERTY_ONESHOT_RECONNECT / _DISCONNECT). That's exactly what the Connect / Disconnect
buttons in Windows' Bluetooth settings do for audio devices. No admin rights needed.

Only paired audio devices (headphones, earbuds, speakers, headsets). Mice / keyboards / controllers can't be
connected this way.
"""
import ctypes
import difflib
import re
import time
from ctypes import HRESULT, POINTER, c_ulong, c_void_p
from ctypes.wintypes import BOOL, DWORD, LPWSTR, UINT

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown

KSPROPSETID_BtAudio = GUID("{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}")
ONESHOT_RECONNECT, ONESHOT_DISCONNECT = 0, 1
KSPROPERTY_TYPE_GET = 0x00000001
STATE_ACTIVE = 0x1


class KSPROPERTY(ctypes.Structure):
    _fields_ = [("Set", GUID), ("Id", c_ulong), ("Flags", c_ulong)]


class IConnector(IUnknown):
    _iid_ = GUID("{9c2c4058-23f5-41de-877a-df3af236a09e}")


IConnector._methods_ = [
    COMMETHOD([], HRESULT, "GetType", (["out"], POINTER(DWORD), "pType")),
    COMMETHOD([], HRESULT, "GetDataFlow", (["out"], POINTER(DWORD), "pFlow")),
    COMMETHOD([], HRESULT, "ConnectTo", (["in"], POINTER(IConnector), "pConnectTo")),
    COMMETHOD([], HRESULT, "Disconnect"),
    COMMETHOD([], HRESULT, "IsConnected", (["out"], POINTER(BOOL), "pbConnected")),
    COMMETHOD([], HRESULT, "GetConnectedTo", (["out"], POINTER(POINTER(IConnector)), "ppConTo")),
    COMMETHOD([], HRESULT, "GetConnectorIdConnectedTo", (["out"], POINTER(LPWSTR), "ppwstrConnectorId")),
    COMMETHOD([], HRESULT, "GetDeviceIdConnectedTo", (["out"], POINTER(LPWSTR), "ppwstrDeviceId")),
]


class IDeviceTopology(IUnknown):
    _iid_ = GUID("{2A07407E-6497-4A18-9787-32F79BD0D98F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetConnectorCount", (["out"], POINTER(UINT), "pCount")),
        COMMETHOD([], HRESULT, "GetConnector", (["in"], UINT, "nIndex"),
                  (["out"], POINTER(POINTER(IConnector)), "ppConnector")),
        COMMETHOD([], HRESULT, "GetSubunitCount", (["out"], POINTER(UINT), "pCount")),
        COMMETHOD([], HRESULT, "GetSubunit", (["in"], UINT, "nIndex"), (["out"], POINTER(c_void_p), "ppSubunit")),
        COMMETHOD([], HRESULT, "GetPartById", (["in"], UINT, "nId"), (["out"], POINTER(c_void_p), "ppPart")),
        COMMETHOD([], HRESULT, "GetDeviceId", (["out"], POINTER(LPWSTR), "ppwstrDeviceId")),
        COMMETHOD([], HRESULT, "GetSignalPath", (["in"], c_void_p, "pIPartFrom"), (["in"], c_void_p, "pIPartTo"),
                  (["in"], BOOL, "bRejectMixedPaths"), (["out"], POINTER(c_void_p), "ppParts")),
    ]


class IKsControl(IUnknown):
    _iid_ = GUID("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _methods_ = [
        COMMETHOD([], HRESULT, "KsProperty", (["in"], POINTER(KSPROPERTY), "Property"), (["in"], c_ulong, "PropertyLength"),
                  (["in"], c_void_p, "PropertyData"), (["in"], c_ulong, "DataLength"),
                  (["in"], POINTER(c_ulong), "BytesReturned")),
        COMMETHOD([], HRESULT, "KsMethod", (["in"], c_void_p, "Method"), (["in"], c_ulong, "MethodLength"),
                  (["in"], c_void_p, "MethodData"), (["in"], c_ulong, "DataLength"),
                  (["in"], POINTER(c_ulong), "BytesReturned")),
        COMMETHOD([], HRESULT, "KsEvent", (["in"], c_void_p, "Event"), (["in"], c_ulong, "EventLength"),
                  (["in"], c_void_p, "EventData"), (["in"], c_ulong, "DataLength"),
                  (["in"], POINTER(c_ulong), "BytesReturned")),
    ]


def _init_com():
    try:
        comtypes.CoInitializeEx(0x0)
    except OSError:
        pass


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _device_name(endpoint_name: str) -> str:
    """'Headphones (AirPods)' / 'Headset (AirPods Hands-Free)' -> 'AirPods'"""
    m = re.search(r"\((.+)\)\s*$", endpoint_name or "")
    n = m.group(1) if m else (endpoint_name or "")
    n = re.sub(r"\s+(Hands-?Free(\s+AG\s+Audio)?|Stereo|AG Audio)$", "", n, flags=re.I)
    # "- Find My" is part of the AirPods' own Bluetooth name (Apple adds it) — the headphones' ONLY endpoints
    # carry it, so it's trimmed from the name, never used to skip the endpoint. "A2DP SNK" = the music profile.
    n = re.sub(r"\s*-\s*Find\s*My\b.*$", "", n, flags=re.I)
    n = re.sub(r"\s+A2DP(\s+SNK)?$", "", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip()


def devices() -> dict:
    """{device name: {"connected": bool, "filters": [ks filter ids], "endpoints": [names]}} for Bluetooth audio."""
    _init_com()
    from pycaw.pycaw import AudioUtilities
    enum = AudioUtilities.GetDeviceEnumerator()
    coll = enum.EnumAudioEndpoints(2, 0x1 | 0x8 | 0x4)          # all directions; active + unplugged + not present
    out: dict = {}
    for i in range(coll.GetCount()):
        try:
            dev = coll.Item(i)
            topo = dev.Activate(IDeviceTopology._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IDeviceTopology)
            filt = topo.GetConnector(0).GetDeviceIdConnectedTo()
            if "bth" not in (filt or "").lower():                     # bthenum / bthhfenum = Bluetooth
                continue
            try:
                name = AudioUtilities.CreateDevice(dev).FriendlyName or ""
            except Exception:
                name = ""
            dn = _device_name(name) or "Bluetooth device"
            d = out.setdefault(dn, {"connected": False, "filters": [], "endpoints": []})
            d["connected"] |= dev.GetState() == STATE_ACTIVE
            if filt not in d["filters"]:
                d["filters"].append(filt)
            d["endpoints"].append(name)
        except Exception:
            continue
    return out


def _oneshot(filter_id: str, which: int):
    _init_com()
    from pycaw.pycaw import AudioUtilities
    dev = AudioUtilities.GetDeviceEnumerator().GetDevice(filter_id)
    ks = dev.Activate(IKsControl._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IKsControl)
    prop = KSPROPERTY(KSPROPSETID_BtAudio, which, KSPROPERTY_TYPE_GET)
    ret = c_ulong(0)
    ks.KsProperty(ctypes.byref(prop), ctypes.sizeof(prop), None, 0, ctypes.byref(ret))


def _find(name: str, devs: dict):
    q = _norm(name)
    q2 = _norm(re.sub(r"\b(my|the|bluetooth|headphones?|earbuds?|buds|speaker)\b", "", name or "", flags=re.I))
    best, score = None, 0.0
    for dn in devs:
        n = _norm(dn)
        s = max(1.0 if q and (q == n) else 0.92 if q and (q in n or n in q) else 0,
                0.88 if q2 and q2 in n else 0,
                difflib.SequenceMatcher(None, q, n).ratio())
        if s > score or (s == score and best and (devs[dn]["connected"], -len(dn)) >
                                                 (devs[best]["connected"], -len(best))):
            best, score = dn, s                        # (a tie: the connected one, then the plainest name)
    return best if score >= 0.6 else None


def _wait_state(dn: str, want: bool, secs: float) -> bool:
    end = time.time() + secs
    while time.time() < end:
        time.sleep(0.5)
        d = devices().get(dn)
        if d and d["connected"] == want:
            return True
    return False


def bluetooth(action: str = "list", device: str = "", **_) -> str:
    action = (action or "list").lower().replace("-", "").replace(" ", "")
    try:
        devs = devices()
    except Exception as e:
        return f"Couldn't read Bluetooth audio devices: {e}"
    if action in ("list", "status", "devices"):
        if not devs:
            return "No paired Bluetooth headphones or speakers found."
        return "Bluetooth audio devices: " + "; ".join(
            f"{n} ({'connected' if d['connected'] else 'not connected'})" for n, d in devs.items())
    if not device and len(devs) == 1:
        device = next(iter(devs))
    dn = _find(device, devs)
    if not dn:
        names = ", ".join(devs) or "none"
        return f"No paired Bluetooth audio device like '{device}'. Paired: {names}."
    d = devs[dn]
    # the stereo (music) driver first: reconnecting it brings the device back properly
    filters = sorted(d["filters"], key=lambda f: "hfenum" in f.lower())
    try:
        if action in ("disconnect", "off"):
            if not d["connected"]:
                return f"{dn} is already disconnected."
            for f in filters:
                try:
                    _oneshot(f, ONESHOT_DISCONNECT)
                except Exception as e:
                    print(f"[Bluetooth] disconnect via {f[:40]}…: {e}")
            ok = _wait_state(dn, False, 6)
            return f"Disconnected {dn}." if ok else f"Asked {dn} to disconnect; Windows still shows it connected."
        cycled = False
        if action in ("reconnect", "restart", "reset", "disconnectandreconnect"):
            cycled = True
            if d["connected"]:
                for f in filters:
                    try:
                        _oneshot(f, ONESHOT_DISCONNECT)
                    except Exception as e:
                        print(f"[Bluetooth] disconnect via {f[:40]}…: {e}")
                _wait_state(dn, False, 6)
                time.sleep(1.0)
            action = "connect"
        if action in ("connect", "on"):
            if d["connected"] and not cycled:
                return f"{dn} is already connected."
            errors = []
            for f in filters:
                try:
                    _oneshot(f, ONESHOT_RECONNECT)
                except Exception as e:
                    errors.append(str(e))
            ok = _wait_state(dn, True, 10)
            if ok:
                return f"{'Reconnected' if cycled else 'Connected'} {dn}."
            return (f"Asked {dn} to connect but it didn't come up — make sure it's on and nearby (AirPods: out "
                    f"of the case, or case open)." + (f" ({errors[0][:80]})" if errors else ""))
        return "Bluetooth actions: list, connect, disconnect, reconnect."
    except Exception as e:
        return f"Bluetooth {action} failed: {e}"


TOOLS = {"bluetooth": bluetooth}
DECLARATIONS = [{
    "name": "bluetooth",
    "description": ("Connect, disconnect or reconnect the user's paired Bluetooth headphones / earbuds / speakers "
                    "(e.g. their AirPods) instantly, or list them with connected status. 'reconnect' = disconnect "
                    "then connect again (fixes bad audio). Only audio devices."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "list | connect | disconnect | reconnect"},
        "device": {"type": "string", "description": "the device's name, e.g. 'AirPods' (empty if only one)"}},
        "required": ["action"]},
}]
