# Opens a replay in iRacing through Windows accessibility (UI Automation), the interface screen readers use:
# finds the iRacing app window, opens Replays, finds the row with this replay file and presses its Launch link.
# It only touches the iRacing app window, never the sim. Prints one word: launched, nowindow, noreplays, notfound
# (or "found" with -DryRun).
param([Parameter(Mandatory = $true)][string]$File, [switch]$DryRun)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$Scope = [System.Windows.Automation.TreeScope]
$Invoke = [System.Windows.Automation.InvokePattern]::Pattern

function Find-All($el) { $el.FindAll($Scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) }

$ui = $A::RootElement.FindFirst($Scope::Children,
    (New-Object System.Windows.Automation.PropertyCondition($A::NameProperty, 'iRacing')))
if (-not $ui) { 'nowindow'; exit }

function Find-Row {
    foreach ($el in (Find-All $ui)) {
        if ($el.Current.Name -eq $File -and $el.Current.ControlType -eq [System.Windows.Automation.ControlType]::DataItem) {
            return [System.Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($el)
        }
    }
    return $null
}

$row = $null
for ($i = 0; $i -lt 3 -and -not $row; $i++) {      # the first query wakes Chromium's accessibility tree up
    $row = Find-Row
    if (-not $row) {
        $link = Find-All $ui | Where-Object { $_.Current.Name -eq 'Replays' -and
            $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::Hyperlink } | Select-Object -First 1
        if ($link) { $link.GetCurrentPattern($Invoke).Invoke() }
        Start-Sleep -Seconds 5
    }
}
if (-not $row) { 'notfound'; exit }
$launch = Find-All $row | Where-Object { $_.Current.Name -match 'Launch' -and
    $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::Hyperlink } | Select-Object -First 1
if (-not $launch) { 'notfound'; exit }
if ($DryRun) { 'found'; exit }
$launch.GetCurrentPattern($Invoke).Invoke()
'launched'
