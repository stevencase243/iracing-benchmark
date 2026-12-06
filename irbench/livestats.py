"""Cheap live PC stats for the overlay: CPU load, memory, GPU load/temp/VRAM (NVIDIA via NVML),
CPU temperature (from HWiNFO's shared memory when HWiNFO is running with it turned on), iRacing fps.
Everything is read in-process (no helper programs), so it barely touches the CPU."""
import ctypes
import mmap
import struct
from ctypes import byref, c_uint, c_ulonglong, c_void_p, Structure

from . import irsdk

k32 = ctypes.windll.kernel32


class _FT(Structure):
    _fields_ = [("lo", c_uint), ("hi", c_uint)]

    def v(self):
        return (self.hi << 32) | self.lo


class _MEM(Structure):
    _fields_ = [("len", c_uint), ("load", c_uint), ("total", c_ulonglong), ("avail", c_ulonglong),
                ("pt", c_ulonglong), ("pa", c_ulonglong), ("vt", c_ulonglong), ("va", c_ulonglong), ("ve", c_ulonglong)]


class Stats:
    def __init__(self):
        self.prev = None
        self.nv = None
        self.gpu = None
        from .cputemp import CpuTemp
        self.ctemp = CpuTemp()
        try:
            nv = ctypes.WinDLL("nvml.dll")
            if nv.nvmlInit_v2() == 0:
                h = c_void_p()
                if nv.nvmlDeviceGetHandleByIndex_v2(0, byref(h)) == 0:
                    self.nv, self.gpu = nv, h
        except OSError:
            pass

    def cpu(self):
        idle, kern, user = _FT(), _FT(), _FT()
        k32.GetSystemTimes(byref(idle), byref(kern), byref(user))
        now = (idle.v(), kern.v() + user.v())
        pct = None
        if self.prev:
            di, dt = now[0] - self.prev[0], now[1] - self.prev[1]
            pct = max(0.0, min(100.0, 100.0 * (dt - di) / dt)) if dt else None
        self.prev = now
        return pct

    @staticmethod
    def mem():
        m = _MEM()
        m.len = ctypes.sizeof(_MEM)
        k32.GlobalMemoryStatusEx(byref(m))
        return (m.total - m.avail) / 2**30, m.total / 2**30

    def gpu_stats(self):
        if not self.nv:
            return {}
        out = {}

        class Util(Structure):
            _fields_ = [("gpu", c_uint), ("mem", c_uint)]

        class Mem(Structure):
            _fields_ = [("total", c_ulonglong), ("free", c_ulonglong), ("used", c_ulonglong)]
        u, t, m = Util(), c_uint(), Mem()
        if self.nv.nvmlDeviceGetUtilizationRates(self.gpu, byref(u)) == 0:
            out["load"] = u.gpu
        if self.nv.nvmlDeviceGetTemperature(self.gpu, 0, byref(t)) == 0:
            out["temp"] = t.value
        if self.nv.nvmlDeviceGetMemoryInfo(self.gpu, byref(m)) == 0:
            out["vram_used"], out["vram_total"] = m.used / 2**30, m.total / 2**30
        return out

    def cpu_temp(self):
        return self.ctemp.read()

    @staticmethod
    def fps():
        v, _ = irsdk.snapshot(("FrameRate",), want_info=False)
        return v.get("FrameRate") if v else None

    def read(self):
        used, total = self.mem()
        return {"cpu": self.cpu(), "ram_used": used, "ram_total": total, "cpu_temp": self.cpu_temp(),
                "fps": self.fps(), **{"gpu_" + k: v for k, v in self.gpu_stats().items()}}
