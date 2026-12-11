# Keeps SimRig reachable during long unattended benchmark runs.
# Run it yourself in an administrator PowerShell:   powershell -ExecutionPolicy Bypass -File keep_simrig_online.ps1
# Undo everything it changed:                       powershell -ExecutionPolicy Bypass -File keep_simrig_online.ps1 -Undo
#
# What it changes (and saves the old values first, to %LOCALAPPDATA%\irbench\backups\power_before.json):
#   1. The wired network adapter(s): "Allow the computer to turn off this device to save power" -> off.
#   2. Sleep and hibernate while plugged in -> Never (they are already Never on SimRig; set again only if not).
# It does NOT change the display timeout: the screen going dark doesn't stop a run.
param([switch]$Undo)
$ErrorActionPreference = 'Stop'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Please run this in an administrator PowerShell (right-click PowerShell > Run as administrator)."
    exit 1
}
$store = Join-Path $env:LOCALAPPDATA 'irbench\backups\power_before.json'

function Get-AcIndex($sub, $setting) {
    $line = powercfg /query SCHEME_CURRENT $sub $setting | Select-String 'Current AC Power Setting Index'
    return [Convert]::ToInt32(($line -split ':')[-1].Trim(), 16)
}

if ($Undo) {
    if (-not (Test-Path $store)) { Write-Host "Nothing to undo: $store not found."; exit 0 }
    $before = Get-Content $store -Raw | ConvertFrom-Json
    foreach ($a in $before.adapters) {
        $pm = Get-NetAdapterPowerManagement -Name $a.Name
        $pm.AllowComputerToTurnOffDevice = $a.AllowComputerToTurnOffDevice
        $pm | Set-NetAdapterPowerManagement
        Write-Host "Network adapter '$($a.Name)': power saving set back to $($a.AllowComputerToTurnOffDevice)"
    }
    powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP STANDBYIDLE $before.sleep_ac_seconds
    powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE $before.hibernate_ac_seconds
    powercfg /setactive SCHEME_CURRENT
    Write-Host "Sleep after $($before.sleep_ac_seconds) s and hibernate after $($before.hibernate_ac_seconds) s (0 = never), as before."
    Remove-Item $store
    exit 0
}

$adapters = Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' }
$before = [ordered]@{
    saved = (Get-Date).ToString('s')
    adapters = @($adapters | ForEach-Object {
        $pm = Get-NetAdapterPowerManagement -Name $_.Name
        [ordered]@{ Name = $_.Name; AllowComputerToTurnOffDevice = [string]$pm.AllowComputerToTurnOffDevice } })
    sleep_ac_seconds = Get-AcIndex SUB_SLEEP STANDBYIDLE
    hibernate_ac_seconds = Get-AcIndex SUB_SLEEP HIBERNATEIDLE
}
if (-not (Test-Path $store)) {          # keep the first, true "before" if this is run twice
    New-Item -ItemType Directory -Force (Split-Path $store) | Out-Null
    $before | ConvertTo-Json -Depth 4 | Set-Content $store -Encoding utf8
    Write-Host "Saved the current values to $store"
}
foreach ($a in $adapters) {
    $pm = Get-NetAdapterPowerManagement -Name $a.Name
    if ([string]$pm.AllowComputerToTurnOffDevice -ne 'Disabled') {
        $pm.AllowComputerToTurnOffDevice = 'Disabled'
        $pm | Set-NetAdapterPowerManagement
        Write-Host "Network adapter '$($a.Name)': Windows may no longer turn it off to save power."
    } else {
        Write-Host "Network adapter '$($a.Name)': power saving already off."
    }
}
if ($before.sleep_ac_seconds -ne 0) { powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP STANDBYIDLE 0; Write-Host "Sleep: never (plugged in)." }
else { Write-Host "Sleep: already never." }
if ($before.hibernate_ac_seconds -ne 0) { powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE 0; Write-Host "Hibernate: never (plugged in)." }
else { Write-Host "Hibernate: already never." }
powercfg /setactive SCHEME_CURRENT
Write-Host "Done. Undo with: powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Undo"
