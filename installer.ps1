<#
  ADVANCE OBS - installer window.  Double-click Install.bat (it opens this, as administrator).

  Sets up a PC exactly like the tuned main PC, in one go. Each part has its own tick:
    [x] PS5 setup      capture card (found by itself, "Detect"; no card = no install while this is ticked),
                       1080p60, original colours, PS5 game sound, its own mic
    [x] PC Game setup  Game Capture + Display Capture fallback, records at your monitor's full size,
                       streams 1080p, its own mic
    [x] YouTube        channel (chat, subscriber count, logo on stream), stream URL, stream key (optional:
                       Connect Account in OBS works without one), YouTube chat in the Live Chat panel
    [x] Kick           channel, stream URL, stream key, Kick chat in the Live Chat panel
  Both setups = profile + scenes copied from obs-templates\collection_*.json (export_setup.py keeps them
  up to date): round cam + turning ring, socials row, Live Subs (subscriber counts), Intro / Outro, Break,
  game sound, mic filters, volumes; YouTube 12000 kbps + Kick 8000 kbps (own encode, NVENC p7),
  recordings CQP 16 p7, clean gameplay on Intel QSV; the 2 popups, Stop = Outro first, Ctrl+Alt+O;
  OBS as administrator; desktop icons.
  Does the chores by itself:
    - a git clone of GitHub: gets the newest files first (git pull --ff-only, never over local changes),
      then starts again with them (-NoUpdate skips this)
    - OBS Studio (33+), Python, FFmpeg missing: installed with winget as soon as the window opens, one after
      the other (each row also has its own button)
    - the 2 OBS plugins missing: install.py downloads the tested builds from their GitHub releases
      (SHA-256 checked) when you click Install
  Everything is done by install.py (the engine); this window collects your choices and shows its output.

  Options:  -Silent           no window: take the saved / detected choices and install (log in the console)
            -TestConfig DIR   write to another OBS settings folder (a test; no admin tasks, no icons)
            -Screenshot FILE  build the window, save a picture of it, close (for checking the layout)
            -NoElevate        do not ask Windows for administrator rights (the window asks once by itself)
            -NoUpdate         do not get the newest files from GitHub first
            -NoAuto           do not install missing programs by themselves (their buttons still work)
            -Demo             sample names in the fields (for README pictures; use with -TestConfig)
#>
param(
    [switch]$Silent,
    [string]$TestConfig = '',
    [string]$Screenshot = '',
    [switch]$NoElevate,
    [switch]$NoUpdate,
    [switch]$NoAuto,
    [switch]$Demo
)
# 'Continue': in Windows PowerShell a native program writing to stderr would otherwise stop the script
$ErrorActionPreference = 'Continue'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path $Here 'install.py'
$LogFile = Join-Path $Here 'install_last.log'
$KeyFile = Join-Path $Here '.stream_keys.tmp'

# ------------------------------------------------------------------------------------------ helpers
function Join-Args([string[]]$List) {
    # Windows command-line quoting (CommandLineToArgvW rules), so names / folders with spaces, quotes
    # or a trailing \ reach Python unchanged
    $out = foreach ($a in $List) {
        if ($null -eq $a -or $a -eq '') { '""'; continue }
        if ($a -notmatch '[\s"]') { $a; continue }
        $s = '"'; $bs = 0
        foreach ($ch in $a.ToCharArray()) {
            if ($ch -eq '\') { $bs++ }
            elseif ($ch -eq '"') { $s += ('\' * (2 * $bs + 1)) + '"'; $bs = 0 }
            else { $s += ('\' * $bs) + $ch; $bs = 0 }
        }
        $s + ('\' * (2 * $bs)) + '"'
    }
    return ($out -join ' ')
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# ---- newest files first: in a git clone of GitHub, pull the latest version (fast-forward only: local changes
# are never overwritten; no git, offline or a ZIP download = go on with the files here). New files came =
# start this window again, so it runs the new code. Runs before the elevation: git as the user who owns the files.
function Update-FromGitHub {
    if (-not (Test-Path -LiteralPath (Join-Path $Here '.git'))) { return $false }
    if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { return $false }
    $env:GIT_TERMINAL_PROMPT = '0'                       # never wait for a login
    $safe = 'safe.directory=' + ($Here -replace '\\', '/')
    try {
        $before = [string](& git.exe -c $safe -C $Here rev-parse HEAD 2>$null)
        & git.exe -c $safe -C $Here pull --ff-only --quiet 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { return $false }
        $after = [string](& git.exe -c $safe -C $Here rev-parse HEAD 2>$null)
        return [bool]($before -and $after -and $before -ne $after)
    } catch { return $false }
}
if (-not $NoUpdate -and -not $Silent -and -not $TestConfig -and -not $Screenshot -and -not $Demo) {
    if (Update-FromGitHub) {
        $again = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-File', $PSCommandPath, '-NoUpdate')
        if ($NoElevate) { $again += '-NoElevate' }
        if ($NoAuto) { $again += '-NoAuto' }
        Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList (Join-Args $again)
        exit 0
    }
}

# ---- one click = run as administrator: Windows asks once (Yes), then everything runs without more questions
# (plugins into ProgramData, the "OBS as administrator" tasks, winget). "No" = go on without; Windows then
# asks again for the OBS-as-administrator part only.
if (-not $Silent -and -not $NoElevate -and -not $TestConfig -and -not $Screenshot -and -not (Test-Admin)) {
    try {
        $again = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-File', $PSCommandPath, '-NoElevate', '-NoUpdate')
        if ($NoAuto) { $again += '-NoAuto' }
        Start-Process -FilePath 'powershell.exe' -Verb RunAs -WindowStyle Hidden -ErrorAction Stop -ArgumentList (Join-Args $again)
        exit 0
    } catch {}
}

function Update-PathFromRegistry {
    # a program winget just installed is on the PATH of new windows only: read it again
    $m = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $u = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (@($m, $u) | Where-Object { $_ }) -join ';'
}

function Find-Python {
    # python.exe 3.9+ (not the Microsoft Store stub in WindowsApps)
    $cands = New-Object System.Collections.Generic.List[string]
    try {
        $st = Get-Content -Raw -LiteralPath (Join-Path $Here 'settings.json') -ErrorAction Stop | ConvertFrom-Json
        if ($st.python) { $cands.Add((Join-Path (Split-Path -Parent $st.python) 'python.exe')) }
    } catch {}
    foreach ($py in @('py.exe', "$env:WINDIR\py.exe", "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe")) {
        try {
            $exe = & $py -3 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { $cands.Add(([string]$exe).Trim()) }
        } catch {}
    }
    foreach ($c in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) { $cands.Add($c.Source) }
    foreach ($pat in @("$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe")) {
        Get-ChildItem -Path $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $cands.Add($_.FullName) }
    }
    foreach ($c in $cands) {
        if (-not $c -or $c -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $c)) { continue }
        try {
            $v = & $c -c 'import sys; print(1 if sys.version_info >= (3, 9) else 0)' 2>$null
            if ($LASTEXITCODE -eq 0 -and "$v".Trim() -eq '1') { return $c }
        } catch {}
    }
    return ''
}

function Find-Obs {
    $base = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\OBS Studio' -ErrorAction SilentlyContinue).'(default)'
    foreach ($p in @($(if ($base) { Join-Path $base 'bin\64bit\obs64.exe' }), "$env:ProgramFiles\obs-studio\bin\64bit\obs64.exe")) {
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return ''
}

function Test-Winget { return [bool](Get-Command winget.exe -ErrorAction SilentlyContinue) }

function Invoke-Probe([string]$Py) {
    # install.py --probe: what this PC has + the defaults (JSON, ASCII). Changes nothing.
    if (-not $Py) { return $null }
    try {
        $txt = (& $Py -I $Engine --probe 2>$null) -join "`n"
        if ($LASTEXITCODE -ne 0 -or -not $txt) { return $null }
        return ($txt | ConvertFrom-Json)
    } catch { return $null }
}

function Get-EngineArgs($c) {
    # the window's choices -> install.py options
    $a = New-Object System.Collections.Generic.List[string]
    foreach ($x in @('-u', '-I', $Engine, '--yes', '--setups', $c.Setups, '--rec-dir', $c.RecDir, '--clean-dir', $c.CleanDir,
                     '--brand', $c.Brand, '--stream-to', $c.StreamTo,
                     '--youtube', $c.YouTube, '--youtube-name', $c.YouTubeName, '--youtube-server', $c.YouTubeUrl,
                     '--kick-channel', $c.Kick, '--kick-server', $c.KickUrl, '--instagram', $c.Instagram,
                     '--youtube-chat', $c.YouTubeChat, '--kick-chat', $c.KickChat, '--log', $LogFile)) { $a.Add([string]$x) }
    if ($c.Default) { $a.Add('--default'); $a.Add($c.Default) }
    if ($c.Capture) { $a.Add('--capture'); $a.Add($c.Capture) }
    if ($c.Webcam) { $a.Add('--webcam'); $a.Add($c.Webcam) }
    foreach ($k in @('ps5', 'pc')) {
        if ($c.Mics[$k]) { $a.Add("--mic-$k"); $a.Add($c.Mics[$k]) }
    }
    if (-not $c.Admin) { $a.Add('--no-admin') }
    if (-not $c.Icons) { $a.Add('--no-shortcuts') }
    if ($TestConfig) { $a.Add('--obs-config'); $a.Add($TestConfig) }
    return , $a.ToArray()
}

function Start-Engine([string]$Py, [string[]]$EngineArgs, [string]$KickKey, [string]$YtKey, [bool]$Sandboxed) {
    # starts install.py hidden; its output goes to install_last.log (read by the caller).
    # Stream keys go by environment variable (or a file the engine deletes at once), never on the command line.
    Remove-Item -LiteralPath $LogFile -Force -ErrorAction SilentlyContinue
    $args2 = [System.Collections.Generic.List[string]]$EngineArgs
    if ($Sandboxed) {
        # started from inside another app's sandbox (e.g. the Claude desktop app): Windows would put OBS's
        # settings in that app's private copy of AppData. A process made by WMI runs outside it.
        if ($KickKey -or $YtKey) {
            $j = @{ kick = $KickKey; youtube = $YtKey } | ConvertTo-Json -Compress
            Set-Content -LiteralPath $KeyFile -Value $j -Encoding UTF8 -NoNewline -ErrorAction Stop
            $args2.Add('--key-file'); $args2.Add($KeyFile)
        }
        $cmd = '"' + $Py + '" ' + (Join-Args $args2.ToArray())
        $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $Here } -ErrorAction Stop
        if ($r.ReturnValue -ne 0) { throw "could not start the installer (WMI $($r.ReturnValue))" }
        return [int]$r.ProcessId
    }
    if ($KickKey) { $env:AO_KICK_KEY = $KickKey }
    if ($YtKey) { $env:AO_YT_KEY = $YtKey }
    try {
        $p = Start-Process -FilePath $Py -ArgumentList (Join-Args $args2.ToArray()) -WorkingDirectory $Here -WindowStyle Hidden -PassThru -ErrorAction Stop
    } finally {
        Remove-Item Env:\AO_KICK_KEY -ErrorAction SilentlyContinue
        Remove-Item Env:\AO_YT_KEY -ErrorAction SilentlyContinue
    }
    return [int]$p.Id
}

function Test-ProcessAlive([int]$ProcId) { return [bool](Get-Process -Id $ProcId -ErrorAction SilentlyContinue) }

function Close-Obs {
    # the admin OBS can only be closed by the task "\Advance OBS\Close OBS" (or by the user)
    if (-not (Get-Process obs64 -ErrorAction SilentlyContinue)) { return $true }
    $task = Get-ScheduledTask -TaskPath '\Advance OBS\' -TaskName 'Close OBS' -ErrorAction SilentlyContinue
    if ($task) { Start-ScheduledTask -TaskPath '\Advance OBS\' -TaskName 'Close OBS' }
    else { Get-Process obs64 -ErrorAction SilentlyContinue | ForEach-Object { [void]$_.CloseMainWindow() } }
    for ($i = 0; $i -lt 60; $i++) {
        if (-not (Get-Process obs64 -ErrorAction SilentlyContinue)) { return $true }
        Start-Sleep -Milliseconds 250
        [System.Windows.Forms.Application]::DoEvents()
    }
    return -not (Get-Process obs64 -ErrorAction SilentlyContinue)
}

function Backup-OldObs([string]$Into) {
    # zip of %APPDATA%\obs-studio (holds stream keys + logins: keep it private), checked, then the folder is removed
    $src = Join-Path $env:APPDATA 'obs-studio'
    if (-not (Test-Path -LiteralPath $src)) { return 'no old OBS settings' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    New-Item -ItemType Directory -Force -Path $Into -ErrorAction Stop | Out-Null
    $zip = Join-Path $Into ('OBS-before-AdvanceOBS_{0}.zip' -f (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'))
    [System.IO.Compression.ZipFile]::CreateFromDirectory($src, $zip, 'Optimal', $true)
    $z = [System.IO.Compression.ZipFile]::OpenRead($zip)
    try { $n = $z.Entries.Count } finally { $z.Dispose() }
    if ($n -lt 1) { throw "the backup $zip is empty - nothing was removed" }
    Remove-Item -LiteralPath $src -Recurse -Force -ErrorAction Stop
    return "old OBS settings backed up ($n files) to $zip, then removed"
}

function OnOff([bool]$b) { if ($b) { 'on' } else { 'off' } }

# ------------------------------------------------------------------------------------------ silent mode
if ($Silent) {
    $py = Find-Python
    if (-not $py) { Write-Host '[!!] Python 3 not found. Install it: winget install Python.Python.3.12'; exit 1 }
    $p = Invoke-Probe $py
    if (-not $p) { Write-Host '[!!] install.py --probe failed'; exit 1 }
    if ($p.obs.running -and -not $TestConfig) { Write-Host '[!!] OBS is open: close it first.'; exit 1 }
    $d = $p.defaults
    $c = @{ Setups = $d.setups; RecDir = $d.rec_dir; CleanDir = $d.clean_dir; Brand = $d.brand; StreamTo = $d.stream_to
            YouTube = $d.youtube; YouTubeName = $d.youtube_name; YouTubeUrl = $d.youtube_server
            Kick = $d.kick_channel; KickUrl = $d.kick_server; Instagram = $d.instagram
            YouTubeChat = (OnOff $d.youtube_chat); KickChat = (OnOff $d.kick_chat); Default = $d.default_setup
            Capture = $d.capture; Webcam = $d.webcam; Mics = @{}; Admin = $true; Icons = $true }
    $procId = Start-Engine $py (Get-EngineArgs $c) '' '' ([bool]$p.sandbox)
    function Read-Log {
        # the engine keeps the log open while it writes: read it shared
        if (-not (Test-Path -LiteralPath $LogFile)) { return '' }
        try {
            $fs = New-Object IO.FileStream($LogFile, 'Open', 'Read', 'ReadWrite')
            try { return (New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8)).ReadToEnd() } finally { $fs.Dispose() }
        } catch { return '' }
    }
    $pos = 0
    while ($true) {
        $alive = Test-ProcessAlive $procId
        $all = Read-Log
        if ($all.Length -gt $pos) { Write-Host -NoNewline $all.Substring($pos); $pos = $all.Length }
        if (-not $alive) { break }
        Start-Sleep -Milliseconds 300
    }
    $all = Read-Log
    if ($all.Length -gt $pos) { Write-Host -NoNewline $all.Substring($pos) }
    $rc = 1
    if ($all -match 'EXITCODE=(\d+)') { $rc = [int]$Matches[1] }
    exit $rc
}

# ------------------------------------------------------------------------------------------ the window
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace AO -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[void][AO.Dpi]::SetProcessDPIAware()
[System.Windows.Forms.Application]::EnableVisualStyles()

$C = @{
    Bg = [Drawing.Color]::FromArgb(22, 23, 29); Panel = [Drawing.Color]::FromArgb(31, 33, 41)
    Field = [Drawing.Color]::FromArgb(40, 43, 54); Fg = [Drawing.Color]::FromArgb(238, 240, 246)
    Dim = [Drawing.Color]::FromArgb(139, 143, 163); Accent = [Drawing.Color]::FromArgb(124, 92, 255)
    Ok = [Drawing.Color]::FromArgb(74, 222, 128); Warn = [Drawing.Color]::FromArgb(251, 191, 36)
    Bad = [Drawing.Color]::FromArgb(248, 113, 113)
}
$Font = New-Object Drawing.Font('Segoe UI', 9.5)
$Bold = New-Object Drawing.Font('Segoe UI', 9.5, [Drawing.FontStyle]::Bold)
$Mono = New-Object Drawing.Font('Consolas', 9)
$TICK = [string][char]0x2714; $CROSS = [string][char]0x2716; $DOT = [string][char]0x25CF

$form = New-Object Windows.Forms.Form
$form.Text = 'Advance OBS - Installer' + $(if (Test-Admin) { '  (administrator)' } else { '' })
$form.AutoScaleDimensions = New-Object Drawing.SizeF(96, 96)
$form.AutoScaleMode = 'Dpi'
$form.Font = $Font
$form.BackColor = $C.Bg
$form.ForeColor = $C.Fg
$form.StartPosition = 'CenterScreen'
$wa = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$form.Size = New-Object Drawing.Size([Math]::Min(1260, $wa.Width), [Math]::Min(1290, $wa.Height))
$form.MinimumSize = New-Object Drawing.Size(900, 600)
try { $form.Icon = [Drawing.Icon]::ExtractAssociatedIcon((Find-Obs)) } catch {}

function New-Label([string]$Text, $Color = $null, $F = $null, [int]$MaxW = 0) {
    $l = New-Object Windows.Forms.Label
    $l.Text = $Text; $l.AutoSize = $true; $l.Margin = New-Object Windows.Forms.Padding(3, 6, 3, 3)
    if ($Color) { $l.ForeColor = $Color }
    if ($F) { $l.Font = $F }
    if ($MaxW) { $l.MaximumSize = New-Object Drawing.Size($MaxW, 0) }
    return $l
}
function New-Text([string]$Text = '', [int]$W = 300, [switch]$Secret) {
    $t = New-Object Windows.Forms.TextBox
    $t.Text = $Text; $t.Width = $W; $t.BackColor = $C.Field; $t.ForeColor = $C.Fg; $t.BorderStyle = 'FixedSingle'
    if ($Secret) { $t.UseSystemPasswordChar = $true }
    return $t
}
function New-Combo([int]$W = 300) {
    $b = New-Object Windows.Forms.ComboBox
    $b.DropDownStyle = 'DropDownList'; $b.Width = $W; $b.FlatStyle = 'Flat'; $b.BackColor = $C.Field; $b.ForeColor = $C.Fg
    return $b
}
function New-Button([string]$Text, [int]$W = 0, [switch]$Primary) {
    $b = New-Object Windows.Forms.Button
    $b.Text = $Text; $b.FlatStyle = 'Flat'; $b.AutoSize = $true; $b.Cursor = 'Hand'
    $b.FlatAppearance.BorderColor = $C.Accent
    $b.BackColor = $(if ($Primary) { $C.Accent } else { $C.Field }); $b.ForeColor = $C.Fg
    if ($W) { $b.AutoSize = $false; $b.Width = $W; $b.Height = 30 }
    if ($Primary) { $b.Font = $Bold }
    return $b
}
function New-Check([string]$Text, [bool]$On = $true, [switch]$Head) {
    $c = New-Object Windows.Forms.CheckBox
    $c.Text = $Text; $c.Checked = $On; $c.AutoSize = $true; $c.ForeColor = $C.Fg; $c.Margin = New-Object Windows.Forms.Padding(3, 4, 3, 2)
    if ($Head) { $c.Font = $Bold; $c.Margin = New-Object Windows.Forms.Padding(3, 2, 3, 6) }
    return $c
}
function New-Group([string]$Title) {
    $g = New-Object Windows.Forms.GroupBox
    $g.Text = $Title; $g.ForeColor = $C.Fg; $g.Font = $Bold; $g.AutoSize = $true; $g.AutoSizeMode = 'GrowAndShrink'
    $g.Padding = New-Object Windows.Forms.Padding(10, 6, 10, 8); $g.Margin = New-Object Windows.Forms.Padding(6)
    $t = New-Object Windows.Forms.TableLayoutPanel
    $t.ColumnCount = 3; $t.AutoSize = $true; $t.AutoSizeMode = 'GrowAndShrink'; $t.Font = $Font
    $t.Location = New-Object Drawing.Point(10, 24)
    [void]$t.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('AutoSize')))
    [void]$t.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('AutoSize')))
    [void]$t.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('AutoSize')))
    $g.Controls.Add($t)
    return @{ Box = $g; Table = $t; Head = $null }
}
function Add-Row($G, $A, $B = $null, $X = $null) {
    $t = $G.Table; $r = $t.RowCount; $t.RowCount = $r + 1
    [void]$t.RowStyles.Add((New-Object Windows.Forms.RowStyle('AutoSize')))
    if ($A -is [string]) { $A = New-Label $A $C.Dim }
    $t.Controls.Add($A, 0, $r)
    if ($B) { $t.Controls.Add($B, 1, $r) }
    if ($X) { $t.Controls.Add($X, 2, $r) }
    if (-not $B -and -not $X) { $t.SetColumnSpan($A, 3) }
    elseif ($B -and -not $X) { $t.SetColumnSpan($B, 2) }
}
function Add-Head($G, $Check) {
    # the section's own tick: unticked = every other field of the section is greyed out
    Add-Row $G $Check
    $G.Head = $Check
}
function Set-Section($G) {
    $on = $G.Head.Checked -and -not $script:Busy
    foreach ($ctl in $G.Table.Controls) { if ($ctl -ne $G.Head) { $ctl.Enabled = $on } }
}
function New-Flow() {
    $f = New-Object Windows.Forms.FlowLayoutPanel
    $f.AutoSize = $true; $f.AutoSizeMode = 'GrowAndShrink'; $f.WrapContents = $false; $f.Margin = New-Object Windows.Forms.Padding(0)
    return $f
}

# ---- layout: header, 2 columns, log + buttons
$root = New-Object Windows.Forms.TableLayoutPanel
$root.Dock = 'Fill'; $root.ColumnCount = 2; $root.RowCount = 2; $root.AutoScroll = $true; $root.Padding = New-Object Windows.Forms.Padding(8, 4, 8, 0)
[void]$root.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('Percent', 50)))
[void]$root.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('Percent', 50)))
[void]$root.RowStyles.Add((New-Object Windows.Forms.RowStyle('AutoSize')))
[void]$root.RowStyles.Add((New-Object Windows.Forms.RowStyle('AutoSize')))

$head = New-Object Windows.Forms.FlowLayoutPanel
$head.FlowDirection = 'TopDown'; $head.AutoSize = $true; $head.Dock = 'Top'; $head.WrapContents = $false
$title = New-Label 'ADVANCE OBS' $C.Fg (New-Object Drawing.Font('Segoe UI', 18, [Drawing.FontStyle]::Bold))
$sub = New-Label ('Tick what you want, check the fields, click Install. Your PS5 / PC Game setups, round cam, socials, live ' +
                  'subscriber counts, Intro / Outro, YouTube + Kick, clean gameplay recording - all set up for you.') $C.Dim $null 1150
$banner = New-Label '' $C.Warn $Bold
$banner.Visible = $false
$head.Controls.AddRange(@($title, $sub, $banner))
$root.Controls.Add($head, 0, 0); $root.SetColumnSpan($head, 2)

$left = New-Object Windows.Forms.FlowLayoutPanel
$left.FlowDirection = 'TopDown'; $left.WrapContents = $false; $left.AutoSize = $true; $left.Dock = 'Fill'
$right = New-Object Windows.Forms.FlowLayoutPanel
$right.FlowDirection = 'TopDown'; $right.WrapContents = $false; $right.AutoSize = $true; $right.Dock = 'Fill'
$root.Controls.Add($left, 0, 1); $root.Controls.Add($right, 1, 1)

# ---- 1. what this PC needs
$g1 = New-Group '1. What this PC needs'
$need = @{}
foreach ($row in @(
        @{ K = 'obs'; L = 'OBS Studio'; B = 'Install OBS'; Id = 'OBSProject.OBSStudio' },
        @{ K = 'python'; L = 'Python 3 (popups, helpers)'; B = 'Install Python'; Id = 'Python.Python.3.12' },
        @{ K = 'ffmpeg'; L = 'FFmpeg (outro on files)'; B = 'Install FFmpeg'; Id = 'Gyan.FFmpeg' },
        @{ K = 'plugins'; L = 'OBS plugins'; B = 'Plugin pages'; Id = '' },
        @{ K = 'gpu'; L = 'Graphics card'; B = ''; Id = '' },
        @{ K = 'admin'; L = 'Administrator'; B = ''; Id = '' },
        @{ K = 'obsopen'; L = 'OBS right now'; B = ''; Id = '' })) {
    $st = New-Label '...' $C.Dim $null 390
    $btn = $null
    if ($row.B) { $btn = New-Button $row.B; $btn.Visible = $false; $btn.Tag = $row.Id }
    Add-Row $g1 $row.L $st $btn
    $need[$row.K] = @{ Status = $st; Button = $btn }
}
$left.Controls.Add($g1.Box)

# ---- 2. PS5
$g2 = New-Group '2. PS5 setup'
$cbPs5 = New-Check 'Install the PS5 setup  (PS5 -> capture card -> this PC)' $true -Head
Add-Head $g2 $cbPs5
$cmbCard = New-Combo 250
$bDetect = New-Button 'Detect'
Add-Row $g2 'Capture card' $cmbCard $bDetect
$cardInfo = New-Label '' $C.Dim $null 480
Add-Row $g2 $cardInfo
$cmbMicPs5 = New-Combo 330
Add-Row $g2 'Mic (PS5)' $cmbMicPs5
$left.Controls.Add($g2.Box)

# ---- 3. PC Game
$g3 = New-Group '3. PC Game setup'
$cbPc = New-Check 'Install the PC Game setup  (games on this PC)' $true -Head
Add-Head $g3 $cbPc
$pcInfo = New-Label '' $C.Dim $null 480
Add-Row $g3 $pcInfo
$cmbMicPc = New-Combo 330
Add-Row $g3 'Mic (PC Game)' $cmbMicPc
$left.Controls.Add($g3.Box)

# ---- 4. folders
$g4 = New-Group '4. Folders'
$tbRec = New-Text '' 250; $tbClean = New-Text '' 250
$bRec = New-Button 'Browse'; $bClean = New-Button 'Browse'
Add-Row $g4 'Recordings (camera + mic)' $tbRec $bRec
Add-Row $g4 'Clean gameplay (no cam / mic)' $tbClean $bClean
$left.Controls.Add($g4.Box)

# ---- 5. YouTube
$g5 = New-Group '5. YouTube'
$cbYt = New-Check 'Go live on YouTube  (stream, chat, subscriber count, logo on stream)' $true -Head
Add-Head $g5 $cbYt
$tbYt = New-Text '' 330; $tbYtName = New-Text '' 330; $tbYtUrl = New-Text '' 330; $tbYtKey = New-Text '' 330 -Secret
Add-Row $g5 'Channel link or @handle' $tbYt
Add-Row $g5 'Name on stream' $tbYtName
Add-Row $g5 'Stream URL' $tbYtUrl
Add-Row $g5 'Stream key (optional)' $tbYtKey
$ytKeyNote = New-Label '' $C.Dim $null 310
Add-Row $g5 '' $ytKeyNote
$cbYtChat = New-Check 'YouTube chat in the Live Chat panel'
Add-Row $g5 $cbYtChat
$right.Controls.Add($g5.Box)

# ---- 6. Kick
$g6 = New-Group '6. Kick'
$cbKick = New-Check 'Go live on Kick  (stream, chat, follower count, logo on stream)' $true -Head
Add-Head $g6 $cbKick
$tbKick = New-Text '' 330; $tbKickUrl = New-Text '' 330; $tbKickKey = New-Text '' 330 -Secret
Add-Row $g6 'Channel link or name' $tbKick
Add-Row $g6 'Stream URL' $tbKickUrl
Add-Row $g6 'Stream key' $tbKickKey
$kickKeyNote = New-Label '' $C.Dim $null 310
Add-Row $g6 '' $kickKeyNote
$cbKickChat = New-Check 'Kick chat in the Live Chat panel'
Add-Row $g6 $cbKickChat
$right.Controls.Add($g6.Box)

# ---- 7. on stream
$g7 = New-Group '7. You on stream'
$tbBrand = New-Text '' 300; $tbInsta = New-Text '' 300; $cmbCam = New-Combo 300
Add-Row $g7 'Channel name (popups)' $tbBrand
Add-Row $g7 'Instagram name (optional)' $tbInsta
Add-Row $g7 'Webcam (round cam)' $cmbCam
$chatNote = New-Label '' $C.Dim $null 500
Add-Row $g7 $chatNote
$right.Controls.Add($g7.Box)

# ---- 8. options
$g8 = New-Group '8. Options'
$cmbDefault = New-Combo 160
Add-Row $g8 'OBS opens with' $cmbDefault
$cbAdmin = New-Check 'Run OBS as administrator (Game Capture grabs games that run as admin)'
$cbIcons = New-Check 'Desktop icons "OBS - PS5" / "OBS - PC Game"'
$cbClean = New-Check 'Start clean: zip the old OBS settings, then remove them' $false
Add-Row $g8 $cbAdmin; Add-Row $g8 $cbIcons; Add-Row $g8 $cbClean
$right.Controls.Add($g8.Box)

$Groups = @($g1, $g2, $g3, $g4, $g5, $g6, $g7, $g8)
$Sections = @($g2, $g3, $g5, $g6)

# ---- log + buttons
$bottom = New-Object Windows.Forms.TableLayoutPanel
$bottom.Dock = 'Bottom'; $bottom.Height = 175; $bottom.ColumnCount = 1; $bottom.RowCount = 3
$bottom.Padding = New-Object Windows.Forms.Padding(14, 4, 14, 10)
[void]$bottom.RowStyles.Add((New-Object Windows.Forms.RowStyle('AutoSize')))
[void]$bottom.RowStyles.Add((New-Object Windows.Forms.RowStyle('Percent', 100)))
[void]$bottom.RowStyles.Add((New-Object Windows.Forms.RowStyle('AutoSize')))
$bar = New-Flow
$bInstall = New-Button 'Install' 160 -Primary
$bRefresh = New-Button 'Look again' 110
$bClose = New-Button 'Close' 100
$progress = New-Object Windows.Forms.ProgressBar
$progress.Style = 'Marquee'; $progress.Width = 200; $progress.Visible = $false; $progress.Margin = New-Object Windows.Forms.Padding(12, 10, 3, 3)
$result = New-Label '' $C.Fg $Bold 700
$result.Margin = New-Object Windows.Forms.Padding(12, 9, 3, 3)
$bar.Controls.AddRange(@($bInstall, $bRefresh, $bClose, $progress, $result))
$log = New-Object Windows.Forms.TextBox
$log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'; $log.Dock = 'Fill'; $log.Font = $Mono
$log.BackColor = $C.Panel; $log.ForeColor = $C.Fg; $log.BorderStyle = 'FixedSingle'; $log.WordWrap = $true
$next = New-Flow
$next.Visible = $false
$nextText = New-Label '' $C.Fg $null 760
$bOpenPs5 = New-Button 'Open OBS - PS5'; $bOpenPc = New-Button 'Open OBS - PC Game'
$next.Controls.AddRange(@($nextText, $bOpenPs5, $bOpenPc))
$bottom.Controls.Add($bar, 0, 0); $bottom.Controls.Add($log, 0, 1); $bottom.Controls.Add($next, 0, 2)
$form.Controls.Add($bottom)
$form.Controls.Add($root)
$root.BringToFront()          # docking: the bottom panel first, the scroll area fills the rest

# ------------------------------------------------------------------------------------------ state
$script:Py = ''
$script:Probe = $null
$script:ProcId = 0
$script:LogPos = 0
$script:Busy = $false
$script:Job = ''
$script:Filled = $false
$script:Auto = $false          # installing what is missing by itself (one winget after the other)
$script:AutoTried = @{}

function Write-Log([string]$Text) {
    $log.AppendText(($Text -replace "`r?`n", "`r`n"))
}

function Set-Need([string]$K, [string]$Text, $Color, [bool]$ShowButton = $false) {
    $n = $need[$K]
    $n.Status.Text = $Text; $n.Status.ForeColor = $Color
    if ($n.Button) { $n.Button.Visible = $ShowButton -and -not $script:Busy }
}

function Set-ComboItems($Combo, [string[]]$Items, [string]$Pick) {
    $Combo.Items.Clear()
    foreach ($i in $Items) { if ($i -ne $null -and $i -ne '') { [void]$Combo.Items.Add($i) } }
    $ix = -1
    if ($Pick) { $ix = $Combo.Items.IndexOf($Pick) }
    if ($ix -lt 0 -and $Combo.Items.Count) { $ix = 0 }
    $Combo.SelectedIndex = $ix
}

$NONE = '(none found)'; $MIC_CAM = 'Webcam''s own mic'; $MIC_DEF = 'Windows default mic'

function Get-Card { $c = [string]$cmbCard.SelectedItem; if ($c -eq $NONE) { '' } else { $c } }

function Update-CardInfo {
    # what the PS5 setup will use; red = no card = Install is blocked while PS5 is ticked
    if (-not $cbPs5.Checked) { $cardInfo.Text = 'Not installed.'; $cardInfo.ForeColor = $C.Dim; return }
    $card = Get-Card
    if (-not $card) {
        $cardInfo.Text = ("$CROSS No capture card found. Plug it into a USB 3 port on the back of the PC (no hub), " +
                          "turn the PS5 on, then click Detect. Install waits until a card is found (or untick PS5).")
        $cardInfo.ForeColor = $C.Bad; return
    }
    $d = $script:Probe.defaults
    $snd = $(if ($d -and $d.capture_audio) { $d.capture_audio } else { 'not found - pick "Game Audio" in OBS later' })
    $txt = ("$TICK $card -> 1920x1080, 60 fps, uncompressed, colour range Full, no colour filters (the original " +
            "picture). Game sound: $snd")
    if ($card -match 'usb ?2') {
        $cardInfo.Text = $txt + "`n$DOT USB 2 mode (max 1080p50): use a blue USB 3 port on the back, with a USB 3 cable."
        $cardInfo.ForeColor = $C.Warn
    } else { $cardInfo.Text = $txt; $cardInfo.ForeColor = $C.Ok }
}

function Update-ChatNote {
    $on = @()
    if ($cbYt.Checked -and $cbYtChat.Checked) { $on += 'YouTube' }
    if ($cbKick.Checked -and $cbKickChat.Checked) { $on += 'Kick' }
    if (-not $on.Count) {
        $chatNote.Text = 'Live Chat panel: off (no chat ticked). Subscriber counts on the stream still work.'
        $chatNote.ForeColor = $C.Dim; return
    }
    $chatNote.Text = ('Live Chat panel in OBS: ' + ($on -join ' + ') + ' chat, shows by itself when you go live. ' +
                      'Hide it any time: OBS menu Docks > untick Live Chat.')
    $chatNote.ForeColor = $C.Ok
}

function Update-KeyNotes {
    $p = $script:Probe
    $ytConn = $p -and ($p.youtube_connected.PSObject.Properties.Value -contains $true)
    if ($p -and $p.youtube_key_set) { $ytKeyNote.Text = 'A YouTube key is saved in OBS: leave empty to keep it.' }
    elseif ($ytConn) { $ytKeyNote.Text = 'Your YouTube account is connected in OBS: leave empty (best).' }
    else {
        $ytKeyNote.Text = ('Empty = in OBS: Settings > Stream > Connect Account (best: title + chat work). ' +
                           'Or paste the key from YouTube Studio > Go live > Stream.')
    }
    if ($p -and $p.kick_key_set) { $kickKeyNote.Text = 'A Kick key is saved in OBS: leave empty to keep it.' }
    else { $kickKeyNote.Text = 'From kick.com > Settings > Stream (Stream URL + Stream Key). Empty = paste it in OBS later.' }
}

function Update-State {
    foreach ($g in $Sections) { Set-Section $g }
    $keep = [string]$cmbDefault.SelectedItem
    $items = @()
    if ($cbPs5.Checked) { $items += 'PS5' }
    if ($cbPc.Checked) { $items += 'PC Game' }
    Set-ComboItems $cmbDefault $items $keep
    $bInstall.Enabled = ($items.Count -gt 0) -and [bool]$script:Py -and -not $script:Busy
    Update-CardInfo
    Update-ChatNote
}

function Update-FromProbe([bool]$Fill) {
    # the "what this PC needs" rows; with $Fill also every field (first look only)
    $wg = Test-Winget
    $obsExe = Find-Obs
    $p = $script:Probe
    if ($obsExe) {
        $ver = (Get-Item -LiteralPath $obsExe).VersionInfo.ProductVersion
        $major = 0; if ($ver -match '^(\d+)') { $major = [int]$Matches[1] }
        # 33+: the plugin builds and the encoder settings are OBS 33's
        if ($major -and $major -lt 33) { Set-Need 'obs' "$CROSS $ver is too old (33+ needed)" $C.Bad $wg; $need.obs.Button.Text = 'Update OBS' }
        else { Set-Need 'obs' "$TICK OBS $ver" $C.Ok }
    } else { Set-Need 'obs' "$CROSS not installed" $C.Bad $wg }
    if ($script:Py) {
        if ($p -and -not $p.tkinter) { Set-Need 'python' "$CROSS Python $($p.python) has no tkinter (reinstall it)" $C.Bad $wg }
        else { Set-Need 'python' ("$TICK Python " + $(if ($p) { $p.python } else { '' })) $C.Ok }
    } else { Set-Need 'python' "$CROSS not installed (needed)" $C.Bad $wg }
    if ($p) {
        if ($p.ffmpeg) { Set-Need 'ffmpeg' "$TICK found" $C.Ok } else { Set-Need 'ffmpeg' "$DOT not found (optional)" $C.Warn $wg }
        $miss = @(); $txt = @(); $later = 0
        foreach ($n in @('source-record', 'aitum-multistream')) {
            $s = $p.plugins.$n
            if ($s -eq 'installed') { $txt += "$n $TICK" }
            elseif ($s -eq 'zip') { $txt += "$n (installs from Prerequisites)"; $later++ }
            elseif ($s -eq 'download') { $txt += "$n (downloads at Install)"; $later++ }
            else { $txt += "$n MISSING"; $miss += $n }
        }
        Set-Need 'plugins' ($txt -join ', ') $(if ($miss.Count) { $C.Bad } elseif ($later) { $C.Warn } else { $C.Ok }) ($miss.Count -gt 0)
        $enc = @{ nvenc = 'NVIDIA NVENC p7'; amd = 'AMD AMF'; qsv = 'Intel Quick Sync'; x264 = 'CPU (x264)' }
        Set-Need 'gpu' ("$TICK " + ($p.gpus -join ' + ') + " -> stream/record " + $enc[$p.stream_encoder] +
                        ", clean gameplay " + $enc[$p.clean_encoder]) $C.Ok
        if ($p.monitor.size.Count -eq 2) {
            $pcInfo.Text = ("$TICK Your main monitor is {0}x{1}: PC Game records at {2}x{3} (full quality), streams at 1080p. " +
                            "Game Capture grabs the game; Display Capture is the fallback for games it can't hook.") -f `
                $p.monitor.size[0], $p.monitor.size[1], $p.monitor.canvas[0], $p.monitor.canvas[1]
            $pcInfo.ForeColor = $C.Ok
        } else { $pcInfo.Text = "$DOT Main monitor unknown: PC Game records at 1920x1080."; $pcInfo.ForeColor = $C.Warn }
    } else {
        foreach ($k in @('ffmpeg', 'plugins', 'gpu')) { Set-Need $k '(needs Python first)' $C.Dim }
    }
    if (Test-Admin) { Set-Need 'admin' "$TICK yes (no more Windows questions while installing)" $C.Ok }
    else { Set-Need 'admin' "$DOT no - Windows asks once for the OBS-as-administrator part" $C.Warn }
    if (Get-Process obs64 -ErrorAction SilentlyContinue) { Set-Need 'obsopen' "$DOT open - it will be closed before installing (not while you are live)" $C.Warn }
    else { Set-Need 'obsopen' "$TICK closed" $C.Ok }
    if (-not $wg) {
        foreach ($k in @('obs', 'python', 'ffmpeg')) { if ($need[$k].Button) { $need[$k].Button.Visible = $false } }
    }

    $banner.Visible = $false
    if ($p -and $p.sandbox) {
        $banner.Text = 'Started from inside another app: the install runs outside it (Windows keeps that app''s files apart).'
        $banner.Visible = $true
        $cbClean.Checked = $false; $cbClean.Enabled = $false
    }
    if ($TestConfig) { $banner.Text = "TEST: writes to $TestConfig only (no admin tasks, no icons)"; $banner.Visible = $true }

    if (-not $p) { Update-State; return }
    $d = $p.defaults
    $vids = @($p.videos); $ins = @($p.audio_inputs)
    $sel = [string]$cmbCard.SelectedItem
    $cardPick = $(if ($Fill -or -not $sel -or $sel -eq $NONE) { $d.capture } else { $sel })
    $camPick = $(if ($Fill) { $d.webcam } else { [string]$cmbCam.SelectedItem })
    Set-ComboItems $cmbCard (@($vids) + $NONE) $(if ($cardPick) { $cardPick } else { $NONE })
    Set-ComboItems $cmbCam (@($vids) + '(no webcam)') $(if ($camPick) { $camPick } else { '(no webcam)' })
    foreach ($pair in @(@('ps5', $cmbMicPs5), @('pc', $cmbMicPc))) {
        $k = $pair[0]; $cmb = $pair[1]
        $pick = $(if ($Fill) { [string]$d.mic.$k } else { [string]$cmb.SelectedItem })
        if (-not $pick) { $pick = $(if ($Fill -and $d.mic_want.$k -eq 'default') { $MIC_DEF } else { $MIC_CAM }) }
        Set-ComboItems $cmb (@($ins) + $MIC_CAM + $MIC_DEF) $pick
    }
    if ($Fill) {
        $script:Filled = $true
        $set = @($d.setups -split '[,\s]+')
        $cbPs5.Checked = $set -contains '2' -or $set -contains 'ps5'
        $cbPc.Checked = $true                     # PC Game: ticked by default
        $to = @($d.stream_to -split '[,\s]+')
        $cbYt.Checked = $to -contains 'youtube'; $cbKick.Checked = $to -contains 'kick'
        $cbYtChat.Checked = [bool]$d.youtube_chat; $cbKickChat.Checked = [bool]$d.kick_chat
        $tbRec.Text = $d.rec_dir; $tbClean.Text = $d.clean_dir
        $tbBrand.Text = $d.brand; $tbYt.Text = $d.youtube; $tbYtName.Text = $d.youtube_name; $tbYtUrl.Text = $d.youtube_server
        $tbKick.Text = $d.kick_channel; $tbKickUrl.Text = $d.kick_server; $tbInsta.Text = $d.instagram
        Update-State
        $names = @{ ps5 = 'PS5'; pc = 'PC Game' }
        if ($d.default_setup -and $names[$d.default_setup]) { Set-ComboItems $cmbDefault @($cmbDefault.Items) $names[$d.default_setup] }
    }
    Update-KeyNotes
    Update-State
}

function Get-Mic($Combo) {
    $m = [string]$Combo.SelectedItem
    if ($m -eq $MIC_CAM) { 'webcam' } elseif ($m -eq $MIC_DEF) { 'default' } else { $m }
}

function Get-Choices {
    $set = @()
    if ($cbPs5.Checked) { $set += 'ps5' }
    if ($cbPc.Checked) { $set += 'pc' }
    $to = @()
    if ($cbYt.Checked) { $to += 'youtube' }
    if ($cbKick.Checked) { $to += 'kick' }
    $map = @{ 'PS5' = 'ps5'; 'PC Game' = 'pc' }
    $cam = [string]$cmbCam.SelectedItem; if ($cam -eq '(no webcam)') { $cam = '' }
    return @{ Setups = ($set -join ','); RecDir = $tbRec.Text.Trim(); CleanDir = $tbClean.Text.Trim(); Brand = $tbBrand.Text.Trim()
              StreamTo = $(if ($to.Count) { $to -join ',' } else { 'none' })
              YouTube = $tbYt.Text.Trim(); YouTubeName = $tbYtName.Text.Trim(); YouTubeUrl = $tbYtUrl.Text.Trim()
              Kick = $tbKick.Text.Trim(); KickUrl = $tbKickUrl.Text.Trim(); Instagram = $tbInsta.Text.Trim()
              YouTubeChat = (OnOff ($cbYt.Checked -and $cbYtChat.Checked)); KickChat = (OnOff ($cbKick.Checked -and $cbKickChat.Checked))
              Default = $map[[string]$cmbDefault.SelectedItem]
              Capture = $(if ($cbPs5.Checked) { Get-Card } else { '' }); Webcam = $cam
              Mics = @{ ps5 = (Get-Mic $cmbMicPs5); pc = (Get-Mic $cmbMicPc) }; Admin = $cbAdmin.Checked; Icons = $cbIcons.Checked }
}

function Test-Choices($c) {
    # returns the problem to show, or '' when the choices can be installed
    if (-not $c.Setups) { return 'Tick at least one setup (2. PS5 or 3. PC Game).' }
    if ($cbPs5.Checked -and -not $c.Capture) {
        return ("PS5 is ticked, but no capture card was found.`n`nPlug the card into a USB 3 port on the back of the PC, " +
                "then click Detect (2. PS5 setup). Or untick PS5 to install without it.")
    }
    if ($cbYt.Checked -and -not $c.YouTube) { return 'YouTube is ticked: type your channel link or @handle (5. YouTube), or untick YouTube.' }
    if ($cbKick.Checked -and -not $c.Kick) { return 'Kick is ticked: type your Kick channel link or name (6. Kick), or untick Kick.' }
    if ($cbYt.Checked -and $c.YouTubeUrl -notmatch '^rtmps?://') { return 'YouTube Stream URL must start with rtmps:// (or rtmp://).' }
    if ($cbKick.Checked -and $c.KickUrl -notmatch '^rtmps?://') { return 'Kick Stream URL must start with rtmps:// (or rtmp://).' }
    if (-not $c.RecDir -or -not $c.CleanDir) { return 'Pick both folders (4. Folders).' }
    return ''
}

function Set-Busy([bool]$On) {
    $script:Busy = $On
    $progress.Visible = $On
    foreach ($g in $Groups) { $g.Box.Enabled = -not $On }
    $bClose.Enabled = -not $On; $bRefresh.Enabled = -not $On
    Update-State
}

function Invoke-Look([bool]$Fill) {
    $form.Cursor = 'WaitCursor'; $result.Text = 'Checking this PC...'; $result.ForeColor = $C.Dim
    [System.Windows.Forms.Application]::DoEvents()
    try {
        $script:Py = Find-Python
        $script:Probe = Invoke-Probe $script:Py
        # the fields are filled from the first look that has Python (it may come only after the auto-install)
        Update-FromProbe ($Fill -or -not $script:Filled)
        $result.Text = ''
        if ($script:Py -and -not $script:Probe) { $result.Text = 'install.py could not check this PC (see the log)'; $result.ForeColor = $C.Bad }
    } finally { $form.Cursor = 'Default' }
}

# ---- winget installs (one at a time, output in the log)
function Start-Winget([string]$Id, [string]$Label) {
    $out = Join-Path $env:TEMP ('advance_obs_winget_{0}.txt' -f [guid]::NewGuid().ToString('N'))
    $a = "install -e --id $Id --accept-package-agreements --accept-source-agreements --disable-interactivity"
    if ($need.obs.Status.Text -like "*too old*" -and $Id -eq 'OBSProject.OBSStudio') { $a = $a -replace '^install', 'upgrade' }
    Write-Log "`n=== $Label (winget $a)`n"
    try { $p = Start-Process -FilePath 'winget.exe' -ArgumentList $a -RedirectStandardOutput $out -WindowStyle Hidden -PassThru -ErrorAction Stop }
    catch { Write-Log "could not start winget: $($_.Exception.Message)`n"; return }
    $script:Job = 'winget'; $script:ProcId = $p.Id; $script:WingetProc = $p; $script:JobOut = $out; $script:LogPos = 0
    Set-Busy $true; $timer.Start()
}

foreach ($k in @('obs', 'python', 'ffmpeg')) {
    $b = $need[$k].Button
    $b.Add_Click({ param($s, $e) Start-Winget ([string]$s.Tag) ([string]$s.Text) })
}

# ---- the chores: what this PC is missing gets installed by itself when the window opens, one after the
# other (each try once; Python first makes the other checks possible). The timer starts the next one.
function Get-MissingApps {
    $list = @()
    if (-not (Find-Obs)) { $list += @{ Id = 'OBSProject.OBSStudio'; Label = 'OBS Studio' } }
    elseif ($need.obs.Status.Text -like '*too old*' -and -not (Get-Process obs64 -ErrorAction SilentlyContinue)) {
        $list += @{ Id = 'OBSProject.OBSStudio'; Label = 'OBS Studio (update)' }
    }
    if (-not $script:Py) { $list += @{ Id = 'Python.Python.3.12'; Label = 'Python 3' } }
    elseif ($script:Probe -and -not $script:Probe.ffmpeg) { $list += @{ Id = 'Gyan.FFmpeg'; Label = 'FFmpeg' } }
    $list | Where-Object { -not $script:AutoTried[$_.Id] }       # callers wrap it in @()
}

function Start-NextChore {
    # $true = a winget install is running now
    if (-not $script:Auto) { return $false }
    $todo = @(Get-MissingApps)
    if (-not $todo.Count) {
        $script:Auto = $false
        Write-Log "`n=== Programs done. Check the fields, then click Install.`n"
        return $false
    }
    $n = $todo[0]
    $script:AutoTried[$n.Id] = $true
    Start-Winget $n.Id $n.Label
    return [bool]$script:Busy
}

function Start-Chores {
    if ($NoAuto -or $TestConfig -or $Screenshot) { return }
    $todo = @(Get-MissingApps)
    if (-not $todo.Count) { return }
    if (-not (Test-Winget)) {
        Write-Log ("`nMissing: " + (($todo | ForEach-Object { $_.Label }) -join ', ') + ". winget is not on this PC: " +
                   "get 'App Installer' from the Microsoft Store, or install them by hand (obsproject.com, python.org), " +
                   "then click Look again.`n")
        return
    }
    Write-Log ("`nInstalling what this PC is missing, one after the other (winget): " +
               (($todo | ForEach-Object { $_.Label }) -join ', ') + $(if (-not $script:Py) { ' (then FFmpeg, if missing)' }) +
               ". Wait until it says done.`n")
    $script:Auto = $true
    [void](Start-NextChore)
}
$need.plugins.Button.Add_Click({
        foreach ($u in $script:Probe.plugin_pages.PSObject.Properties.Value) { Start-Process $u }
        [void][Windows.Forms.MessageBox]::Show(('Download the Windows zip of each missing plugin and put it in' + "`n" +
                (Join-Path $Here 'Prerequisites') + "`n" + 'then click "Look again".'), 'OBS plugins')
    })

# ---- the install itself
$timer = New-Object Windows.Forms.Timer
$timer.Interval = 300
$timer.Add_Tick({
        $file = $(if ($script:Job -eq 'winget') { $script:JobOut } else { $LogFile })
        $alive = Test-ProcessAlive $script:ProcId
        if (Test-Path -LiteralPath $file) {
            try {
                $fs = New-Object IO.FileStream($file, 'Open', 'Read', 'ReadWrite')
                try {
                    if ($fs.Length -gt $script:LogPos) {
                        [void]$fs.Seek($script:LogPos, 'Begin')
                        $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8)
                        $chunk = $sr.ReadToEnd(); $script:LogPos = $fs.Length
                        # winget draws progress bars with \r: keep the text only
                        $chunk = ($chunk -split "`n" | ForEach-Object { ($_ -split "`r")[-1] } | Where-Object { $_ -notmatch '^\s*[-\\|/]\s*$' }) -join "`n"
                        Write-Log ($chunk -replace '(?m)^EXITCODE=\d+\s*$', '')
                    }
                } finally { $fs.Dispose() }
            } catch {}
        }
        if ($alive) { return }
        $timer.Stop()
        if ($script:Job -eq 'winget') {
            $script:WingetProc.WaitForExit(); $rc = $script:WingetProc.ExitCode
            Remove-Item -LiteralPath $script:JobOut -Force -ErrorAction SilentlyContinue
            Write-Log ("`n=== winget finished ({0})`n" -f $(if ($rc -eq 0) { 'OK' } else { "code $rc" }))
            Set-Busy $false
            Update-PathFromRegistry
            Invoke-Look $false
            [void](Start-NextChore)          # the next missing program, if the window is doing the chores
            return
        }
        Remove-Item -LiteralPath $KeyFile -Force -ErrorAction SilentlyContinue
        $all = ''; if (Test-Path -LiteralPath $LogFile) { $all = [IO.File]::ReadAllText($LogFile) }
        $rc = 1; if ($all -match 'EXITCODE=(\d+)') { $rc = [int]$Matches[1] }
        $warns = ([regex]::Matches($all, '\[!!\]')).Count
        Set-Busy $false
        if ($rc -eq 0) {
            $result.Text = $(if ($warns) { "$TICK Installed - read the $warns [!!] line(s) in the log" } else { "$TICK Installed" })
            $result.ForeColor = $(if ($warns) { $C.Warn } else { $C.Ok })
            $p = $script:Probe
            $steps = @('Last steps, in OBS (once per setup):')
            $ytConn = $p -and ($p.youtube_connected.PSObject.Properties.Value -contains $true)
            if ($cbYt.Checked -and -not $tbYtKey.Text.Trim() -and -not $p.youtube_key_set -and -not $ytConn) {
                $steps += '  - YouTube: Settings > Stream > Connect Account.'
            }
            if ($cbKick.Checked -and -not $tbKickKey.Text.Trim() -and -not $p.kick_key_set) {
                $steps += $(if ($cbYt.Checked) { '  - Kick: Docks > Aitum Multistream > Kick (gear) > paste your Kick stream key.' }
                            else { '  - Kick: Settings > Stream > Stream Key: paste your Kick stream key.' })
            }
            if ($cbPs5.Checked) { $steps += '  - PS5: Settings > System > HDMI: HDCP off, Video Output 1080p, HDR off, RGB Range Full.' }
            if ($steps.Count -eq 1) { $steps = @('Nothing left to do: open OBS and go live.') }
            $nextText.Text = $steps -join "`n"
            $bOpenPs5.Visible = $cbPs5.Checked; $bOpenPc.Visible = $cbPc.Checked
            $next.Visible = -not $TestConfig
            $tbYtKey.Text = ''; $tbKickKey.Text = ''
            Invoke-Look $false
        } else {
            $result.Text = "$CROSS The install stopped - read the log (also in install_last.log)"; $result.ForeColor = $C.Bad
        }
    })

$bInstall.Add_Click({
        $c = Get-Choices
        $why = Test-Choices $c
        if ($why) { [void][Windows.Forms.MessageBox]::Show($why, 'Advance OBS', 'OK', 'Warning'); return }
        if (-not $script:Py) { [void][Windows.Forms.MessageBox]::Show('Install Python first (button in 1. What this PC needs).', 'Advance OBS'); return }
        if (-not (Find-Obs)) { [void][Windows.Forms.MessageBox]::Show('Install OBS Studio first (button in 1. What this PC needs).', 'Advance OBS'); return }
        if ($c.StreamTo -eq 'none') {
            $a = [Windows.Forms.MessageBox]::Show("YouTube and Kick are both unticked: OBS is set up for recording only.`n`nGo on?",
                'Advance OBS', 'YesNo', 'Question')
            if ($a -ne 'Yes') { return }
        }
        if (-not $TestConfig -and (Get-Process obs64 -ErrorAction SilentlyContinue)) {
            $a = [Windows.Forms.MessageBox]::Show(("OBS is open. Close it now?`n`nNot while you are live or recording: " +
                    "stop first, then click Yes."), 'Advance OBS', 'YesNo', 'Warning')
            if ($a -ne 'Yes') { return }
            $result.Text = 'Closing OBS...'; [System.Windows.Forms.Application]::DoEvents()
            if (-not (Close-Obs)) { [void][Windows.Forms.MessageBox]::Show('OBS did not close. Close it yourself (also from the tray) and click Install again.', 'Advance OBS'); $result.Text = ''; return }
        }
        $log.Clear()
        if ($cbClean.Checked -and -not $TestConfig) {
            $into = $(if (Test-Path 'D:\') { 'D:\OBS-Backups' } else { Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'OBS-Backups' })
            $a = [Windows.Forms.MessageBox]::Show(("Start clean:`n`n1. zip %APPDATA%\obs-studio (all old profiles, scenes, keys, logins) to $into`n" +
                    "2. remove that folder`n`nYour recordings and OBS itself are not touched. The zip holds stream keys: keep it private.`n`nGo on?"),
                'Advance OBS', 'YesNo', 'Question')
            if ($a -ne 'Yes') { return }
            try { Write-Log ((Backup-OldObs $into) + "`n") }
            catch { [void][Windows.Forms.MessageBox]::Show("Backup failed, nothing removed:`n$($_.Exception.Message)", 'Advance OBS'); return }
        }
        $next.Visible = $false; $result.Text = 'Installing...'; $result.ForeColor = $C.Fg
        Set-Busy $true
        try {
            $kk = $(if ($cbKick.Checked) { $tbKickKey.Text.Trim() } else { '' })
            $yk = $(if ($cbYt.Checked) { $tbYtKey.Text.Trim() } else { '' })
            $script:ProcId = Start-Engine $script:Py (Get-EngineArgs $c) $kk $yk ([bool]$script:Probe.sandbox)
        } catch {
            Set-Busy $false; $result.Text = "$CROSS $($_.Exception.Message)"; $result.ForeColor = $C.Bad; return
        }
        $script:Job = 'install'; $script:LogPos = 0
        $timer.Start()
    })

$openObs = {
    param($s, $e)
    $setup = $(if ($s -eq $bOpenPs5) { 'PS5' } else { 'PC Game' })
    $pyw = Join-Path (Split-Path -Parent $script:Py) 'pythonw.exe'
    Start-Process -FilePath $pyw -ArgumentList (Join-Args @('-I', (Join-Path $Here 'Intro-Outro\open_obs.pyw'), $setup)) -WorkingDirectory $Here
}
$bOpenPs5.Add_Click($openObs); $bOpenPc.Add_Click($openObs)
$bClose.Add_Click({ $form.Close() })
$bRefresh.Add_Click({ Invoke-Look $false })
$bDetect.Add_Click({ Invoke-Look $false })
foreach ($pair in @(@($bRec, $tbRec), @($bClean, $tbClean))) {
    $btn = $pair[0]; $btn.Tag = $pair[1]
    $btn.Add_Click({
            param($s, $e)
            $dlg = New-Object Windows.Forms.FolderBrowserDialog
            $dlg.SelectedPath = $s.Tag.Text
            if ($dlg.ShowDialog() -eq 'OK') { $s.Tag.Text = $dlg.SelectedPath }
        })
}
foreach ($cb in @($cbPs5, $cbPc, $cbYt, $cbKick, $cbYtChat, $cbKickChat)) { $cb.Add_CheckedChanged({ Update-State }) }
$cmbCard.Add_SelectedIndexChanged({ Update-CardInfo })
$tbYt.Add_Leave({
        # a pasted link or @handle: suggest the name on stream
        if (-not $tbYtName.Text.Trim() -and $tbYt.Text -match '@([\w.\-]+)') { $tbYtName.Text = $Matches[1] }
    })
$form.Add_FormClosing({
        param($s, $e)
        if ($script:Busy) { $e.Cancel = $true; [void][Windows.Forms.MessageBox]::Show('Still working - wait until it finishes.', 'Advance OBS') }
    })

$form.Add_Shown({
        Write-Log "Tick what you want, check the fields, then click Install. Your OBS settings change only then.`n"
        Invoke-Look $true
        Start-Chores
        if ($Demo) {
            $tbYt.Text = 'https://www.youtube.com/@YourName'; $tbYtName.Text = 'YourName'; $tbKick.Text = 'yourname'
            $tbInsta.Text = 'yourname'; $tbBrand.Text = 'YOUR CHANNEL'; $banner.Visible = $false
            $tbRec.Text = 'D:\Recordings'; $tbClean.Text = 'D:\Clean_Gameplay'
        }
        if ($Screenshot) {
            [System.Windows.Forms.Application]::DoEvents()
            $bmp = New-Object Drawing.Bitmap($form.Width, $form.Height)
            $form.DrawToBitmap($bmp, (New-Object Drawing.Rectangle(0, 0, $form.Width, $form.Height)))
            $bmp.Save($Screenshot, [Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
            $form.Close()
        }
    })

try {
    [void]$form.ShowDialog()
} catch {
    [void][Windows.Forms.MessageBox]::Show("The installer window stopped:`n$($_.Exception.Message)", 'Advance OBS')
}
