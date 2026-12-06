"""CPU temperature, read the same ways hardware monitors do:
1. HWiNFO's shared memory, when HWiNFO is running with "Shared Memory Support" on.
2. PawnIO, the signed open-source driver that FanControl and LibreHardwareMonitor install
   (https://pawnio.eu). Ryzen: Tctl from the SMU thermal register. Intel: package temperature MSR.
   Needs this program to run as administrator (it does).
Returns None when neither is available."""
import ctypes
import mmap
import os
import platform
import struct
from ctypes import byref, c_size_t, c_uint64, c_void_p, wintypes
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
k32 = ctypes.windll.kernel32
k32.CreateMutexW.restype = wintypes.HANDLE
k32.CreateMutexW.argtypes = [c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.ReleaseMutex.argtypes = [wintypes.HANDLE]

PAWNIO_URL = "https://pawnio.eu"


def hwinfo():
    try:
        mm = mmap.mmap(-1, 4096, "Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
    except OSError:
        return None
    try:
        _sig, _v, _r, _p, _so, _ss, _sn, ro, rs, rn = struct.unpack_from("<IIIqIIIIII", mm, 0)
    finally:
        mm.close()
    try:
        mm = mmap.mmap(-1, ro + rs * rn, "Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
    except OSError:
        return None
    try:
        best = None
        for i in range(rn):
            b = ro + i * rs
            if struct.unpack_from("<I", mm, b)[0] != 1:          # 1 = temperature
                continue
            label = mm[b + 12: b + 140].split(b"\0")[0].decode("latin-1").lower()
            for rank, key in enumerate(("cpu (tctl/tdie)", "cpu package", "cpu (tdie)", "core max")):
                if key in label and (best is None or rank < best[0]):
                    best = (rank, struct.unpack_from("<d", mm, b + 284)[0])
        return best[1] if best else None
    finally:
        mm.close()


class PawnIO:
    """One open PawnIO executor with the right module for this CPU."""

    def __init__(self):
        self.h = None
        dll = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PawnIO" / "PawnIOLib.dll"
        if not dll.exists():
            raise OSError("PawnIO isn't installed")
        self.lib = ctypes.WinDLL(str(dll))
        self.lib.pawnio_open.argtypes = [ctypes.POINTER(wintypes.HANDLE)]
        self.lib.pawnio_load.argtypes = [wintypes.HANDLE, ctypes.c_char_p, c_size_t]
        self.lib.pawnio_execute.argtypes = [wintypes.HANDLE, ctypes.c_char_p, ctypes.POINTER(c_uint64), c_size_t,
                                            ctypes.POINTER(c_uint64), c_size_t, ctypes.POINTER(c_size_t)]
        self.lib.pawnio_close.argtypes = [wintypes.HANDLE]
        vendor = _cpu_vendor()
        if vendor == "AMD":
            self.kind, blob = "amd", (ASSETS / "AMDFamily17.bin").read_bytes()
        elif vendor == "Intel":
            self.kind, blob = "intel", (ASSETS / "IntelMSR.bin").read_bytes()
        else:
            raise OSError("unsupported CPU")
        h = wintypes.HANDLE()
        if self.lib.pawnio_open(byref(h)) < 0:
            raise OSError("couldn't open PawnIO (run as administrator)")
        self.h = h
        if self.lib.pawnio_load(h, blob, len(blob)) < 0:
            self.close()
            raise OSError("this CPU isn't supported by the PawnIO module")
        self.pci = k32.CreateMutexW(None, False, "Global\\Access_PCI")
        if self.kind == "intel":
            self.tjmax = (self.call("ioctl_read_msr", 0x1A2) >> 16) & 0xFF or 100

    def call(self, fn, arg):
        i, o, n = (c_uint64 * 1)(arg), (c_uint64 * 1)(), c_size_t()
        if self.lib.pawnio_execute(self.h, fn.encode(), i, 1, o, 1, byref(n)) < 0:
            raise OSError(f"{fn} failed")
        return o[0]

    def read(self):
        if self.kind == "amd":
            got = k32.WaitForSingleObject(self.pci, 50) in (0, 0x80)     # signalled or abandoned
            try:
                v = self.call("ioctl_read_smn", 0x00059800) & 0xFFFFFFFF  # THM_TCON_CUR_TMP
            finally:
                if got:
                    k32.ReleaseMutex(self.pci)
            t = (v >> 21) * 0.125
            return t - 49 if v & 0x80000 else t                           # range select bit
        v = self.call("ioctl_read_msr", 0x1B1)                            # IA32_PACKAGE_THERM_STATUS
        return float(self.tjmax - ((v >> 16) & 0x7F))

    def close(self):
        if self.h:
            self.lib.pawnio_close(self.h)
            self.h = None


def _cpu_vendor():
    p = platform.processor()
    return "AMD" if "AuthenticAMD" in p or "AMD" in p else "Intel" if "Intel" in p else ""


class CpuTemp:
    """Picks the best available source once and remembers why if there's none."""

    def __init__(self):
        self.source, self.pawn, self.why = None, None, ""
        if hwinfo() is not None:
            self.source = "HWiNFO"
            return
        try:
            self.pawn = PawnIO()
            t = self.pawn.read()
            if 0 < t < 125:
                self.source = "PawnIO"
                return
            self.why = f"odd reading {t}"
        except OSError as e:
            self.why = str(e)
        if self.pawn:
            self.pawn.close()
            self.pawn = None

    def read(self):
        try:
            if self.source == "HWiNFO":
                return hwinfo()
            if self.source == "PawnIO":
                return self.pawn.read()
        except OSError:
            return None
        return None
