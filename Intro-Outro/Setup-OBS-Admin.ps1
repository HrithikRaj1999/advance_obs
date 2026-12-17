# ADVANCE OBS: run OBS as administrator, with no Windows prompt from the desktop icons.
#
# Why (2026-12-17): the user's games (God of War Ragnarok, RE9, Clair Obscur, Ghost of Tsushima,
# Gears E-Day) are set to "Run this program as an administrator". Windows does not let a normal
# program look inside an admin program, so OBS's Game Capture could never grab them
# ("could not open process" in the OBS log) and every game fell back to Display Capture.
# OBS running as admin grabs every game, admin or not, and also gets GPU priority
# (the log line "D3D11 GPU priority setup failed (not admin?)" goes away).
#
# What it does (needs admin once: Windows asks, click Yes):
#   - Task Scheduler tasks "\Advance OBS\<setup>": OBS with --profile/--collection <setup>, run with
#     highest privileges, only while the user is logged on, NORMAL priority (a task's default is
#     below normal), no 72 h time limit. The desktop icons start them through open_obs.pyw.
#   - Task "\Advance OBS\Close OBS": closes OBS the normal way (OBS saves everything). A normal
#     program cannot close an admin OBS itself (Windows blocks the message), so helpers use this.
#   - "Run as administrator" on obs64.exe for the current user, so OBS opened any other way
#     (Start menu, taskbar) is admin too (Windows asks there).
# -Undo removes all of it. Log: obs_admin_setup.log next to this file.
param(
    [string]$Setups = 'PC Game,PS5',     # comma-separated setup (profile + scene collection) names
    [string]$Obs = '',
    [switch]$Undo
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $here 'obs_admin_setup.log'
function Say([string]$m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss ') + $m) -Encoding utf8 }

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    # ask Windows for admin rights once and run this same script again
    $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Setups "{1}"' -f $MyInvocation.MyCommand.Path, $Setups
    if ($Obs) { $a += ' -Obs "{0}"' -f $Obs }
    if ($Undo) { $a += ' -Undo' }
    try {
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $a -Verb RunAs -WindowStyle Hidden -Wait -PassThru
        exit $p.ExitCode
    } catch {
        Say "admin rights refused or failed: $($_.Exception.Message)"
        exit 5
    }
}

if (-not $Obs) {
    $base = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\OBS Studio' -ErrorAction SilentlyContinue).'(default)'
    $Obs = if ($base) { Join-Path $base 'bin\64bit\obs64.exe' } else { 'C:\Program Files\obs-studio\bin\64bit\obs64.exe' }
}
$layers = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers'
$folder = '\Advance OBS\'

try {
    if ($Undo) {
        Get-ScheduledTask -TaskPath $folder -ErrorAction SilentlyContinue | Unregister-ScheduledTask -Confirm:$false
        if (Test-Path $layers) { Remove-ItemProperty -Path $layers -Name $Obs -ErrorAction SilentlyContinue }
        Say "UNDO: tasks in $folder and the admin flag on $Obs removed"
        exit 0
    }
    if (-not (Test-Path $Obs)) { throw "OBS not found: $Obs" }
    $dir = Split-Path -Parent $Obs
    $principal = New-ScheduledTaskPrincipal -UserId $me.Name -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -Priority 4 -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
    foreach ($t in ($Setups -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
        $action = New-ScheduledTaskAction -Execute $Obs -WorkingDirectory $dir `
            -Argument ('--profile "{0}" --collection "{0}"' -f $t)
        Register-ScheduledTask -TaskPath $folder -TaskName $t -Action $action -Principal $principal -Settings $settings `
            -Description "Advance OBS: opens OBS ($t) as administrator, so Game Capture can grab admin games" -Force | Out-Null
        Say "task $folder$t -> $Obs (admin, normal priority, no time limit)"
    }
    $close = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument (
        '-NoProfile -WindowStyle Hidden -Command "Get-Process obs64 -ErrorAction SilentlyContinue | ForEach-Object { [void]$_.CloseMainWindow() }"')
    Register-ScheduledTask -TaskPath $folder -TaskName 'Close OBS' -Action $close -Principal $principal -Settings $settings `
        -Description 'Advance OBS: closes OBS normally (it saves everything)' -Force | Out-Null
    Say "task ${folder}Close OBS"
    if (-not (Test-Path $layers)) { New-Item -Path $layers -Force | Out-Null }
    Set-ItemProperty -Path $layers -Name $Obs -Value '~ RUNASADMIN'
    Say "obs64.exe always runs as administrator: $Obs"
    exit 0
} catch {
    Say "FAILED: $($_.Exception.Message)"
    exit 1
}
