# Adds your intro before and outro after any video (Advance OBS).
# Drag one or more videos onto Add-Intro-Outro.bat. Output is saved next to each video as
# "<name> (with intro+outro).mp4". The original video is never changed.

param([switch]$NoPause, [switch]$OutroOnly, [Parameter(ValueFromRemainingArguments = $true)][string[]]$Videos)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
# your videos in this folder: the first *Intro*.mp4 and *Outro*.mp4 (e.g. MyChannel_Intro.mp4)
$intro = Get-ChildItem -LiteralPath $here -Filter '*Intro*.mp4' | Sort-Object Name | Select-Object -First 1 -ExpandProperty FullName
$outro = Get-ChildItem -LiteralPath $here -Filter '*Outro*.mp4' | Sort-Object Name | Select-Object -First 1 -ExpandProperty FullName
if (-not $outro -or (-not $OutroOnly -and -not $intro)) {
    Write-Host "Put your Intro/Outro video (*Intro*.mp4 / *Outro*.mp4) into $here first." -ForegroundColor Yellow
    if (-not $NoPause) { Read-Host 'Press Enter to close' }
    exit 1
}
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
    Write-Host 'ffmpeg is needed for this (winget install Gyan.FFmpeg), then try again.' -ForegroundColor Yellow
    if (-not $NoPause) { Read-Host 'Press Enter to close' }
    exit 1
}
Start-Transcript -Path (Join-Path $here 'last_run.log') -Force | Out-Null

# Wait until OBS has finished writing the file (it stays locked while being finalised)
function Wait-Unlocked($path) {
    for ($i = 0; $i -lt 60; $i++) {
        try { $s = [IO.File]::Open($path, 'Open', 'Read', 'None'); $s.Close(); return }
        catch { Start-Sleep -Milliseconds 500 }
    }
}

if (-not $Videos) {
    Write-Host 'Drag a video file onto Add-Intro-Outro.bat to use this.' -ForegroundColor Yellow
    Read-Host 'Press Enter to close'
    exit
}

# Every part is made 1920x1080, 60 FPS, 48 kHz stereo so they join cleanly
$fit = 'scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x13101f,fps=60,setsar=1,format=yuv420p'
$aud = 'aformat=sample_rates=48000:channel_layouts=stereo'

foreach ($video in $Videos) {
    if (-not (Test-Path -LiteralPath $video)) { Write-Host "Not found: $video" -ForegroundColor Red; continue }
    Wait-Unlocked $video
    $item = Get-Item -LiteralPath $video
    if ($item.BaseName -like '*(with intro+outro)' -or $item.BaseName -like '*(with outro)') {
        Write-Host "Skipping, already joined: $($item.Name)"; continue
    }
    $suffix = if ($OutroOnly) { '(with outro)' } else { '(with intro+outro)' }
    $out = Join-Path $item.DirectoryName ("{0} {1}.mp4" -f $item.BaseName, $suffix)
    Write-Host "`nProcessing: $($item.Name)" -ForegroundColor Cyan

    # input 0 = the video, then the intro (unless -OutroOnly), then the outro
    $inputs = @('-i', $item.FullName)
    $order = @()
    if (-not $OutroOnly) { $inputs += @('-i', $intro); $order += 1 }
    $order += 0
    $inputs += @('-i', $outro); $order += ($inputs.Count / 2 - 1)
    $mainAudio = '[0:a]'
    $hasAudio = [bool](& ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 -- $item.FullName)
    if (-not $hasAudio) {
        # silent track for videos without sound
        $dur = & ffprobe -v error -show_entries format=duration -of csv=p=0 -- $item.FullName
        $mainAudio = "[$($inputs.Count / 2):a]"
        $inputs += @('-f', 'lavfi', '-t', $dur, '-i', 'anullsrc=r=48000:cl=stereo')
    }
    $graph = ''; $pairs = ''
    foreach ($i in $order) {
        $a = if ($i -eq 0) { $mainAudio } else { "[${i}:a]" }
        $graph += "[${i}:v]$fit[v$i];$a$aud[a$i];"
        $pairs += "[v$i][a$i]"
    }
    $graph += "${pairs}concat=n=$($order.Count):v=1:a=1[v][a]"
    $common = @('-y', '-hide_banner', '-v', 'error', '-stats') + $inputs +
              @('-filter_complex', $graph, '-map', '[v]', '-map', '[a]', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart')

    # GPU encoding (fast); falls back to CPU if the GPU encoder is unavailable
    & ffmpeg @common -c:v h264_nvenc -preset p5 -rc vbr -cq 19 -b:v 0 $out
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'GPU encoder failed, using CPU (slower)...' -ForegroundColor Yellow
        & ffmpeg @common -c:v libx264 -preset medium -crf 18 $out
    }
    if ($LASTEXITCODE -eq 0) { Write-Host "Saved: $out" -ForegroundColor Green }
    else { Write-Host "Failed: $($item.Name)" -ForegroundColor Red }
}
Stop-Transcript | Out-Null
if (-not $NoPause) { Read-Host "`nAll done. Press Enter to close" }
