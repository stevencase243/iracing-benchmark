"""Hardware and software description of this PC for the leaderboard.
Nothing personal: no user name, PC name, serial numbers, file paths or IP addresses."""
import json
import re
import subprocess

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpu = Get-CimInstance Win32_Processor | Select -First 1
$os = Get-CimInstance Win32_OperatingSystem
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$bb = Get-CimInstance Win32_BaseBoard
$bios = Get-CimInstance Win32_BIOS
$ram = @(Get-CimInstance Win32_PhysicalMemory)
$gpus = @(Get-CimInstance Win32_VideoController | ? { $_.Name -notmatch 'Basic Display|Virtual|Parsec|Meta' })
$cls = 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
$vram = @{}
Get-ChildItem $cls | % { $p = Get-ItemProperty $_.PSPath; if ($p.DriverDesc -and $p.'HardwareInformation.qwMemorySize') { $vram[$p.DriverDesc] = [int64]$p.'HardwareInformation.qwMemorySize' } }
$plan = (powercfg /getactivescheme) -replace '^.*\((.*)\).*$', '$1'
function PowerMode($guid) {
  if (-not $guid) { return 'not set' }
  switch ($guid) {
    'ded574b5-45a0-4f42-8737-46345c09c238' { 'Best performance' }
    '961cc777-2547-4f9d-8174-7d86181b8a7a' { 'Best power efficiency' }
    '00000000-0000-0000-0000-000000000000' { 'Balanced' }
    default { "other ($guid)" }
  }
}
$ps = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes'
$hags = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers').HwSchMode
$hvci = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity').Enabled
$gm = (Get-ItemProperty 'HKCU:\Software\Microsoft\GameBar').AutoGameModeEnabled
$sim = Get-Item 'C:\Program Files (x86)\iRacing\iRacingSim64DX11.exe'
$mons = @(Get-CimInstance -Namespace root\wmi WmiMonitorBasicDisplayParams).Count
[pscustomobject]@{
  cpu = @{ name = $cpu.Name.Trim(); cores = $cpu.NumberOfCores; threads = $cpu.NumberOfLogicalProcessors; base_mhz = $cpu.MaxClockSpeed }
  gpus = @($gpus | % { @{ name = $_.Name; driver = $_.DriverVersion; vram_mb = [int](($vram[$_.Name]) / 1MB); refresh_hz = $_.CurrentRefreshRate } })
  ram = @{ total_gb = [math]::Round(($ram | Measure-Object Capacity -Sum).Sum / 1GB); sticks = $ram.Count;
           speed_mts = ($ram | Measure-Object ConfiguredClockSpeed -Maximum).Maximum; rated_mts = ($ram | Measure-Object Speed -Maximum).Maximum;
           part = ($ram | Select -First 1).PartNumber.Trim() }
  board = @{ maker = $bb.Manufacturer; model = $bb.Product; bios = $bios.SMBIOSBIOSVersion }
  windows = @{ name = $os.Caption; version = $cv.DisplayVersion; build = "$($cv.CurrentBuild).$($cv.UBR)" }
  power_plan = $plan
  power_mode = PowerMode $ps.ActiveOverlayAcPowerScheme
  hags = if ($hags -eq 2) { 'on' } elseif ($hags -eq 1) { 'off' } else { 'default' }
  memory_integrity = if ($hvci -eq 1) { 'on' } else { 'off' }
  game_mode = if ($gm -eq 0) { 'off' } else { 'on' }
  monitors_connected = $mons
  iracing_version = if ($sim) { $sim.VersionInfo.ProductVersion } else { $null }
} | ConvertTo-Json -Depth 4 -Compress
"""

_PROCS = r"Get-Process | ? { $_.CPU -ne $null } | Select Name, CPU | ConvertTo-Json -Compress"


def _ps(script):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, creationflags=0x08000000)
    return r.stdout.strip()


def collect():
    try:
        info = json.loads(_ps(_PS))
    except json.JSONDecodeError:
        return {}
    # the leaderboard reads the first GPU, so put the card the game renders on first: a discrete card
    # before the CPU's built-in graphics (Ryzen "AMD Radeon(TM) Graphics", Intel UHD/Iris), then the most video memory
    gpus = info.get("gpus") or []
    if isinstance(gpus, dict):
        gpus = [gpus]
    for g in gpus:
        g["integrated"] = _integrated(g.get("name", ""))
    gpus.sort(key=lambda g: (g["integrated"], -(g.get("vram_mb") or 0)))
    info["gpus"] = gpus
    for g in info.get("gpus", []):
        if "NVIDIA" in g.get("name", "") and g.get("driver"):        # 32.0.16.1088 -> 610.88
            d = g["driver"].replace(".", "")[-5:]
            g["driver_nvidia"] = f"{d[:3]}.{d[3:]}"
    return info


def _integrated(name):
    n = name.lower()
    if any(k in n for k in ("nvidia", "radeon rx", "radeon pro", "radeon vii", "arc(tm) a", "arc a", "arc b")):
        return False
    return bool(re.search(r"radeon\(tm\) graphics|radeon graphics|vega \d+ graphics|radeon \d+m|uhd|iris|"
                          r"intel\(r\) hd|intel\(r\) graphics|arc\(tm\) graphics", n))


def process_cpu():
    """{process name: total CPU seconds so far}, summed over processes with the same name."""
    out = {}
    try:
        for p in json.loads(_ps(_PROCS) or "[]"):
            out[p["Name"]] = out.get(p["Name"], 0) + float(p["CPU"] or 0)
    except (json.JSONDecodeError, TypeError):
        pass
    return out


HIDE = {"Idle", "System", "Registry", "Memory Compression", "Secure System", "smss", "csrss", "wininit",
        "services", "lsass", "winlogon", "fontdrvhost", "svchost", "dwm", "explorer", "sihost", "ctfmon",
        "RuntimeBroker", "conhost", "taskhostw", "powershell", "typeperf", "nvidia-smi", "PresentMon-2.6.1-x64",
        "iRacingSim64DX11"}


def background(before, after, seconds, cores):
    """Apps using CPU during the run: name and average share of the whole CPU (%), busiest first."""
    rows = []
    for name, t in after.items():
        d = t - before.get(name, 0)
        if name in HIDE or d <= 0:
            continue
        rows.append({"name": name, "cpu_pct": round(d / seconds / cores * 100, 2)})
    rows.sort(key=lambda r: -r["cpu_pct"])
    return [r for r in rows if r["cpu_pct"] >= 0.05][:30]


_SNAP = r"Get-Process | Select Name, CPU, WorkingSet64, Id | ConvertTo-Json -Compress"


def process_snapshot():
    """{name: [cpu seconds, working set MB, instance count]} for every process."""
    out = {}
    try:
        for p in json.loads(_ps(_SNAP) or "[]"):
            e = out.setdefault(p["Name"], [0.0, 0.0, 0])
            e[0] += float(p.get("CPU") or 0)
            e[1] += (p.get("WorkingSet64") or 0) / 2**20
            e[2] += 1
    except (json.JSONDecodeError, TypeError):
        pass
    return out


def write_process_table(before, after, seconds, cores, path):
    """Every process during the pass: share of total CPU, memory, instances. Busiest first."""
    rows = []
    for name, (cpu, mem, n) in after.items():
        d = cpu - before.get(name, [cpu])[0]
        rows.append((name, round(max(d, 0) / seconds / cores * 100, 3), round(max(d, 0) / seconds * 100, 1),
                     round(mem), n))
    rows.sort(key=lambda r: -r[1])
    with open(path, "w", encoding="utf-8") as f:
        f.write("process,cpu_pct_of_whole_cpu,cpu_pct_of_one_core,memory_mb,instances\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")


_DEEP = r"""
$ErrorActionPreference = 'SilentlyContinue'
$gc = Get-ItemProperty 'HKCU:\System\GameConfigStore'
$gb = Get-ItemProperty 'HKCU:\Software\Microsoft\GameBar'
$dvr = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR'
$mp = Get-MpComputerStatus
function PowerMode($guid) {
  if (-not $guid) { return 'not set' }
  switch ($guid) {
    'ded574b5-45a0-4f42-8737-46345c09c238' { 'Best performance' }
    '961cc777-2547-4f9d-8174-7d86181b8a7a' { 'Best power efficiency' }
    '00000000-0000-0000-0000-000000000000' { 'Balanced' }
    default { "other ($guid)" }
  }
}
$ps = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes'
function OnOff($v, $default) { if ($v -eq 1) { 'on' } elseif ($v -eq 0) { 'off' } else { "not set (Windows default: $default)" } }
[pscustomobject]@{
  services_running = @(Get-Service | ? Status -eq 'Running' | % Name | Sort-Object)
  startup_apps = @(Get-CimInstance Win32_StartupCommand | % Name | Sort-Object -Unique)
  power_plan = (powercfg /getactivescheme) -replace '^.*\((.*)\).*$', '$1'
  power_mode_plugged_in = PowerMode $ps.ActiveOverlayAcPowerScheme
  power_mode_on_battery = PowerMode $ps.ActiveOverlayDcPowerScheme
  game_capture_allowed = OnOff $dvr.AppCaptureEnabled 'on'
  game_dvr_background_recording = OnOff $dvr.HistoricalCaptureEnabled 'off'
  game_dvr_enabled = OnOff $gc.GameDVR_Enabled 'on'
  game_bar_auto_game_mode = OnOff $gb.AutoGameModeEnabled 'on'
  defender_realtime = $mp.RealTimeProtectionEnabled
  usb_controllers = @(Get-CimInstance Win32_USBController | % Name)
  usb_hid_devices = @(Get-PnpDevice -PresentOnly -Class HIDClass | % FriendlyName | Sort-Object -Unique)
  audio_devices = @(Get-CimInstance Win32_SoundDevice | % Name)
  network_adapters_up = @(Get-NetAdapter | ? Status -eq 'Up' | % { "$($_.InterfaceDescription) $($_.LinkSpeed)" })
  monitors = @(Get-CimInstance -Namespace root\wmi WmiMonitorID | % { -join ($_.UserFriendlyName | ? { $_ } | % { [char]$_ }) })
  display_modes = @(Get-CimInstance Win32_VideoController | % { "$($_.Name): $($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution) @ $($_.CurrentRefreshRate) Hz" })
  pagefile_mb = @(Get-CimInstance Win32_PageFileUsage | % AllocatedBaseSize)
  disks = @(Get-PhysicalDisk | % { "$($_.FriendlyName) $($_.MediaType) $([math]::Round($_.Size/1GB)) GB" })
  uptime_hours = [math]::Round(((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalHours, 1)
} | ConvertTo-Json -Depth 3 -Compress
"""


def deep():
    """Extra detail for AI analysis (kept in the local bundle, not sent to the leaderboard)."""
    try:
        return json.loads(_ps(_DEEP))
    except json.JSONDecodeError:
        return {}
