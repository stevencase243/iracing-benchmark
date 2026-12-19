"""Minimal read-only access to iRacing's telemetry shared memory, plus the broadcast
messages camera/replay tools use (camera switch, replay speed and position)."""
import ctypes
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


FILE_MAP_READ = 0x0004


class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", ctypes.c_ulong),
                ("PartitionId", ctypes.c_ushort), ("RegionSize", ctypes.c_size_t), ("State", ctypes.c_ulong),
                ("Protect", ctypes.c_ulong), ("Type", ctypes.c_ulong)]


kernel32.OpenFileMappingW.restype = ctypes.c_void_p
kernel32.OpenFileMappingW.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_wchar_p]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_size_t]
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MBI), ctypes.c_size_t]
LAST_ERROR = {"code": 0}       # why the shared memory couldn't be opened last time (0: not there / fine)


class _View:
    """iRacing's shared memory, opened read-only and only if the sim made it: never created here (an app that
    created it first, as an administrator, could leave the sim unable to write its telemetry), and mapped
    whole, whatever size this iRacing version makes it."""

    def __init__(self):
        self.h = self.addr = None
        h = kernel32.OpenFileMappingW(FILE_MAP_READ, 0, MEMNAME)
        if not h:
            LAST_ERROR["code"] = ctypes.GetLastError()      # 2: not there (sim not running); 5: access denied
            raise OSError(LAST_ERROR["code"], "iRacing shared memory not available")
        self.h = h
        addr = kernel32.MapViewOfFile(h, FILE_MAP_READ, 0, 0, 0)
        if not addr:
            LAST_ERROR["code"] = ctypes.GetLastError()
            kernel32.CloseHandle(h)
            raise OSError(LAST_ERROR["code"], "iRacing shared memory not readable")
        LAST_ERROR["code"] = 0
        self.addr = addr
        mbi = _MBI()
        kernel32.VirtualQuery(addr, ctypes.byref(mbi), ctypes.sizeof(mbi))
        self.size = mbi.RegionSize or 1164 * 1024
        self.buf = (ctypes.c_char * self.size).from_address(addr)

    def __getitem__(self, sl):
        return self.buf[sl]

    def close(self):
        self.buf = None
        if self.addr:
            kernel32.UnmapViewOfFile(self.addr)
        if self.h:
            kernel32.CloseHandle(self.h)
        self.addr = self.h = None


def _open():
    return _View()


def snapshot(names=(), want_info=True):
    """Returns (values, session_info_yaml) or (None, None) when the sim isn't connected.
    names: var names, or (name, index) for array vars. Missing vars are left out."""
    try:
        mm = _open()
    except OSError:
        return None, None
    try:
        hdr = struct.unpack_from("<10i", mm.buf, 0)
        if not hdr[1] & 1:
            return None, None
        info = mm[hdr[5]: hdr[5] + hdr[4]].split(b"\0")[0].decode("latin-1") if want_info else None
        num_vars, var_off, num_buf = hdr[6], hdr[7], hdr[8]
        bufs = [struct.unpack_from("<2i", mm.buf, 48 + i * 16) for i in range(num_buf)]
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
            vtype, offset = struct.unpack_from("<2i", mm.buf, base)
            name = mm[base + 16: base + 48].split(b"\0")[0].decode()
            if name in wanted:
                fmt, size = TYPES[vtype]
                for idx in wanted[name]:
                    o = offset + (idx or 0) * size
                    key = name if idx is None else f"{name}[{idx}]"
                    vals[key] = struct.unpack_from("<" + fmt, mm.buf, buf_off + o)[0]
        return vals, info
    finally:
        mm.close()


def tick():
    """The sim's latest telemetry tick, or None. It only moves while the sim is really running; after the sim
    exits, the shared memory can linger (kept open by other apps) with its old data and 'connected' flag."""
    try:
        mm = _open()
    except OSError:
        return None
    try:
        hdr = struct.unpack_from("<10i", mm.buf, 0)
        if not hdr[1] & 1:
            return None
        return max(struct.unpack_from("<i", mm.buf, 48 + i * 16)[0] for i in range(hdr[8]))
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
