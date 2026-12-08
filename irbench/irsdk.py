"""Minimal read-only access to iRacing's telemetry shared memory, plus the broadcast
messages camera/replay tools use (camera switch, replay speed and position)."""
import ctypes
import mmap
import re
import struct

MEMNAME = "Local\\IRSDKMemMapFileName"
TYPES = {0: ("c", 1), 1: ("?", 1), 2: ("i", 4), 3: ("I", 4), 4: ("f", 4), 5: ("d", 8)}
CAM_SWITCH_NUM, REPLAY_SET_PLAY_SPEED, REPLAY_SET_PLAY_POSITION, REPLAY_SEARCH = 1, 3, 4, 5

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
_MSG = user32.RegisterWindowMessageW("IRSDK_BROADCASTMSG")


def qpc():
    v = ctypes.c_int64()
    kernel32.QueryPerformanceCounter(ctypes.byref(v))
    return v.value


def broadcast(cmd, var1=0, var2=0, var3=0):
    wparam = (cmd & 0xFFFF) | ((var1 & 0xFFFF) << 16)
    lparam = (var2 & 0xFFFF) | ((var3 & 0xFFFF) << 16)
    user32.SendNotifyMessageW(0xFFFF, _MSG, wparam, lparam)


def set_speed(speed):
    broadcast(REPLAY_SET_PLAY_SPEED, speed, 0)


def seek(frame):
    broadcast(REPLAY_SET_PLAY_POSITION, 0, frame & 0xFFFF, (frame >> 16) & 0xFFFF)


def snapshot(names=(), want_info=True):
    """Returns (values, session_info_yaml) or (None, None) when the sim isn't connected.
    names: var names, or (name, index) for array vars. Missing vars are left out."""
    try:
        mm = mmap.mmap(-1, 1164 * 1024, MEMNAME, access=mmap.ACCESS_READ)
    except OSError:
        return None, None
    try:
        hdr = struct.unpack_from("<10i", mm, 0)
        if not hdr[1] & 1:
            return None, None
        info = mm[hdr[5]: hdr[5] + hdr[4]].split(b"\0")[0].decode("latin-1") if want_info else None
        num_vars, var_off, num_buf = hdr[6], hdr[7], hdr[8]
        bufs = [struct.unpack_from("<2i", mm, 48 + i * 16) for i in range(num_buf)]
        _, buf_off = max(bufs)
        wanted = {}
        for n in names:
            if isinstance(n, tuple):
                wanted.setdefault(n[0], []).append(n[1])
            else:
                wanted.setdefault(n, []).append(None)
        vals = {}
        for i in range(num_vars):
            base = var_off + i * 144
            vtype, offset = struct.unpack_from("<2i", mm, base)
            name = mm[base + 16: base + 48].split(b"\0")[0].decode()
            if name in wanted:
                fmt, size = TYPES[vtype]
                for idx in wanted[name]:
                    o = offset + (idx or 0) * size
                    key = name if idx is None else f"{name}[{idx}]"
                    vals[key] = struct.unpack_from("<" + fmt, mm, buf_off + o)[0]
        return vals, info
    finally:
        mm.close()


def tick():
    """The sim's latest telemetry tick, or None. It only moves while the sim is really running; after the sim
    exits, the shared memory can linger (kept open by other apps) with its old data and 'connected' flag."""
    try:
        mm = mmap.mmap(-1, 1164 * 1024, MEMNAME, access=mmap.ACCESS_READ)
    except OSError:
        return None
    try:
        hdr = struct.unpack_from("<10i", mm, 0)
        if not hdr[1] & 1:
            return None
        return max(struct.unpack_from("<i", mm, 48 + i * 16)[0] for i in range(hdr[8]))
    finally:
        mm.close()


def live(wait=0.5):
    """True if the sim is running and updating its telemetry right now."""
    import time
    a = tick()
    if a is None:
        return False
    time.sleep(wait)
    b = tick()
    return b is not None and b != a


def info_value(info, key):
    m = re.search(rf"\b{key}: (.+)", info or "")
    return _unquote(m.group(1)) if m else None


def _unquote(text):
    """A session info value without the quotes iRacing puts round text since its December 2026 update
    (GroupName: "Cockpit", TrackDisplayName: "Daytona International Speedway")."""
    text = text.strip()
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] == '"' else text


def cockpit_group(info):
    for m in re.finditer(r"GroupNum: (\d+)\s+GroupName: (.+)", info or ""):
        if _unquote(m.group(2)).lower() == "cockpit":
            return int(m.group(1))
    return None


def player(info):
    """(car index, car number) of the replay's player car."""
    m = re.search(r"DriverCarIdx: (\d+)", info or "")
    if not m:
        return None, None
    idx = m.group(1)
    blk = re.search(r"\n - CarIdx: " + idx + r"\n(.*?)(?:\n - CarIdx: |\Z)", info, re.S)
    if not blk:
        return None, None
    n = re.search(r"CarNumberRaw: (-?\d+)", blk.group(1))
    return int(idx), (int(n.group(1)) if n else None)


def car_count(info):
    return len(re.findall(r"\n - CarIdx: \d+", info or ""))
