# Advance OBS

A one-click OBS Studio setup for streamers on Windows. It sends one stream to **YouTube + Kick at the same time**, plays an **Intro and Outro by itself**, and can save a **clean gameplay copy** (game picture + game sound only, no camera, mic or overlays) while you stream or record.

It comes as **3 setups that share the same scripts and features**. Install one, two or all three:

| # | Setup | Use it when |
|---|-------|-------------|
| 1 | **God Mode** (2 PCs) | One PC plays at full speed (e.g. 4K 120 Hz) and a second PC/laptop does all the streaming and recording through a capture card. |
| 2 | **PS5** | PS5 → capture card → your PC. |
| 3 | **PC Game** | You play on the same PC that streams (Game Capture, no capture card). |

One main PC for both PS5 and PC games = install **2 + 3**, then pick the setup with its desktop icon.

---

## What you get

- **Start Streaming** → the stream opens on your Intro video → switches to the game by itself → **YouTube + Kick** go live together, sharing one video encode.
- A window asks **"Also save your gameplay?"** (no answer in 30 s = stream + pure gameplay):
  - **Stream + pure gameplay** = the stream as usual, plus a clean file: game picture + game sound only, no camera, mic or overlays. It's made by its own encoder (Intel Quick Sync when your PC has it), so the stream is not slowed, and it stops by itself with the stream.
  - **Only stream** = just go live, no gameplay file.
- **Start Recording** → a window asks **"Camera + mic or pure gameplay?"** (no answer in 20 s = pure gameplay).
  - Camera + mic = the normal OBS recording (game + cam + mic + overlays).
  - Pure gameplay = only the clean file is kept. If the clean file can't start (no picture), the camera recording carries on, so nothing is lost.
- **Live Chat dock**: your **YouTube live chat on top, Kick chat below**, live inside OBS. The YouTube half finds your live broadcast by itself after Start Streaming. Each chat's header shows an **eye 👁 with how many people are watching right now** on that platform (updates every 10 s). Drag the bar between them to resize, or click ⇆ to put them side by side.
- **Live Subs on the stream**: your socials banner and your **YouTube subscribers + Kick followers** (and Kick subs once you have any) in **one line on top of the camera border**, updating live. A new sub / follower pops a green **+1**.
- **Stop Streaming / Stop Recording** (OBS's own buttons, nothing extra) → the Outro plays first → stream and recording stop by themselves, on every platform. **Ctrl + Alt + O** does the same. Press Stop again during the Outro to stop at once.
- Stopped a recording by hand before the Outro? A copy with the Outro added is saved next to it (needs ffmpeg).
- **Title sync** (optional): the moment you Start Streaming, your YouTube broadcast's title + #hashtags go to Kick (and Twitch) too, so all platforms go live with the same title. Change the title on YouTube while live and Kick follows within a minute.
- Lag protection: Dynamic Bitrate, auto-reconnect (25 tries), and one shared encode for all platforms.
- Layout: game full screen, camera in the bottom-right corner (full 16:9 picture, no crop, no filters) with a thin border fitted on its edges, and one line resting on the border: your socials banner + live sub counts. Scenes: **Intro, Game, Break, Outro**. The mic is only in the Game scene, so Intro / Outro / Break never carry your voice.

| Start Streaming | Start Recording |
|---|---|
| ![Also save your gameplay? Stream + pure gameplay, or only stream](docs/popup-stream.png) | ![What do you want to record? Camera + mic, or pure gameplay](docs/popup-record.png) |

```
┌ Live Chat (OBS dock) ──────────────┐
│ ● YouTube  👁 128        LIVE   ⇆ │   YouTube live chat (finds your live broadcast by itself)
│   ...                              │   👁 = watching on YouTube right now
├──────────── drag to resize ────────┤
│ ● Kick  👁 23     LIVE yourchannel │   Kick chat (kick.com popout chat)
│   ...                              │   👁 = watching on Kick right now
└────────────────────────────────────┘

On the stream, one line on the camera border (Game scene, "Live Subs"):
   ◎ yourname  ▶ YourChannel  ▶ 1,204 SUBSCRIBERS  K 310 FOLLOWERS +1
   ┌──────────────────── camera ─────────────────────┐   socials banner + YouTube subs + Kick followers
```

---

## Prerequisites

| Needed | Why | Get it |
|--------|-----|--------|
| Windows 10 / 11 | | |
| **OBS Studio 30+** (tested on 33.0.3) | the app | https://obsproject.com — open it once, skip the wizard, close it |
| **Python 3.9+** | the popups, title sync, installer | https://www.python.org/downloads/ — tick **"Add python.exe to PATH"** (tkinter is included) |
| **Source Record** plugin | clean gameplay files | https://obsproject.com/forum/resources/source-record.1285/ |
| **Aitum Multistream** plugin | Kick next to YouTube | https://obsproject.com/forum/resources/aitum-multistream.1991/ |
| ffmpeg (optional) | adds the Outro to recordings you stop by hand | `winget install Gyan.FFmpeg` |
| A capture card (setups 1 + 2) | PS5 / gaming PC picture | any UVC card, e.g. a USB 3.0 MS2130 card or an Elgato 4K X |

The installer checks all of these and tells you what's missing. It downloads nothing.

**Offline plugins:** put the two plugin zips (Windows "ProgramData" zips from the links above) in a folder named `Prerequisites` next to `Install.bat`. The installer then installs them for you.

**Quick install of the programs** (PowerShell, one at a time): `winget install OBSProject.OBSStudio`, `winget install Python.Python.3.12`, `winget install Gyan.FFmpeg`.

---

## Install

1. Download this repo (green **Code** button → *Download ZIP*) and unzip it somewhere it can stay, e.g. `C:\advance_obs`. If you move the folder later, run the installer again.
2. Plug in your capture card and webcam (so they're found automatically).
3. **Close OBS**, then double-click **`Install.bat`** and answer the questions. Press Enter to keep a default:
   - which setups (`1` God Mode, `2` PS5, `3` PC Game, e.g. `2,3`)
   - folder for OBS recordings, folder for clean gameplay
   - your channel name (shown on the popups) and YouTube channel (`@handle`, for title sync + the Live Chat dock)
   - your Kick channel name (for the Kick half of the Live Chat dock)
4. Last steps, once per setup:
   1. Open OBS with a desktop icon **"OBS - PS5"** / **"OBS - PC Game"** / **"OBS - God Mode"**.
   2. *Settings → Stream → Connect Account* (YouTube).
   3. *Docks → Aitum Multistream →* Kick (gear) → paste your **Kick stream key**.

The installer backs up every OBS file it changes to `%APPDATA%\obs-studio\advance_obs_backups\<date>`. Run it again any time (new PC, moved folder, new capture card): your YouTube login is kept.

Options for advanced use: `Install.bat --setups 2,3 --rec-dir D:\YT --clean-dir D:\Clean_Gameplay --capture "USB3 Video" --webcam "Logi C270 HD WebCam" --mic webcam --kick-channel yourname --yes` (see the top of `install.py`). The mic is only in the Game scene (never on Intro / Outro / Break); `--mic` picks it: `webcam` (the webcam's own mic, default), `default`, or a mic's name.

### Your own branding

Drop your files here (same names), then run `Install.bat` again:

| File | Used for |
|------|----------|
| `Intro-Outro\<anything>Intro<anything>.mp4` | Intro video (if missing, a simple card with your channel name is made with ffmpeg) |
| `Intro-Outro\<anything>Outro<anything>.mp4` | Outro video |
| `Overlays\socials.png` | the banner above the camera (460 x 56 px) |
| `Break-Screens\Break_BRB.png` | the Break scene (1920 x 1080) |

These files are in `.gitignore`, so your branding never gets uploaded by mistake.

---

## Wiring

### 1 · God Mode (2 PCs: gaming PC at 4K120, stream PC at 1080p60)

```mermaid
flowchart LR
  G[Gaming PC<br/>GPU DisplayPort / HDMI 2.1] -->|HDMI 2.1| X[Passthrough capture card<br/>e.g. Elgato 4K X<br/>or HDMI 2.1 splitter]
  X -->|passthrough 4K120| M[Your monitor]
  X -->|USB 3| S[Stream PC / laptop<br/>OBS: God Mode]
  S -->|LAN cable| R[Router] --> YT[YouTube + Kick]
```

You play at full speed with no Windows "Duplicate" screen. The stream PC gets a 1080p60 copy.

### 2 · PS5 → PC

```mermaid
flowchart LR
  P[PS5] -->|HDMI| C[Capture card IN]
  C -->|HDMI OUT passthrough| T[TV / monitor]
  C -->|USB 3, straight into the PC| PC[PC · OBS: PS5]
  PC --> YT[YouTube + Kick]
```

PS5: *Settings → System → HDMI*: **HDCP off**, Video Output **1080p**, **HDR off**, RGB Range **Full**.

### 3 · PC Game (same PC)

```mermaid
flowchart LR
  Game[Game on this PC] -->|Game Capture| OBS[OBS: PC Game]
  Cam[Webcam] --> OBS
  OBS --> YT[YouTube + Kick]
  OBS -.->|clean file| Clean[(Clean_Gameplay)]
```

The game's sound comes from Game Capture, so the clean file has it too. Desktop Audio starts muted, so the game isn't heard twice. Unmute it if you want Discord or music on stream.

---

## How it flows

### Streaming

```mermaid
flowchart TD
  A[Start Streaming] --> B[Cut to Intro video]
  A --> C[YouTube live + Kick live<br/>one shared encode]
  A --> D{Also save your gameplay?<br/>30 s, default stream + pure gameplay}
  D -->|stream + pure gameplay| E[Clean file starts<br/>game picture + sound only, its own encoder]
  D -->|only stream| F[no gameplay file]
  A --> L[Live Chat dock finds the live<br/>YouTube broadcast: YouTube + Kick chat]
  B --> G[Intro ends: Game scene]
  G --> H[Stop Streaming button / Ctrl+Alt+O]
  H --> I[Outro plays]
  I --> J[Everything stops by itself<br/>YouTube, Kick, clean file]
  C -.-> K[Title sync: YouTube title + tags to Kick at once,<br/>again if the title changes while live]
```

### Recording

```mermaid
flowchart TD
  R[Start Recording] --> Q{Camera + mic or pure gameplay?<br/>20 s, default pure}
  Q -->|Camera + mic| CM[OBS recording: game + cam + mic + overlays]
  Q -->|Pure gameplay| PG[Only the clean file runs<br/>the paused camera copy is deleted at Stop]
  PG -->|no picture from the game source| FB[Camera recording resumes<br/>nothing is lost]
  CM --> S[Stop Recording button] --> O[Outro plays, then the recording stops by itself]
  PG --> S2[Stop Recording button] --> X[stops at once<br/>no Outro in a game-only file]
```

### How the Stop button plays the Outro

OBS doesn't let a script delay its own Stop button: once it stops, the stream is cut at that moment. So the installer turns on OBS's own question *"Stop Stream?" / "Stop Recording?"*.

`Intro-Outro\stop_with_outro.py`, started hidden by `intro_outro_controls.lua`, sees that question the moment it opens. It answers *No* for you and switches to the Outro. When the Outro ends, `auto_intro_outro.lua` stops everything. You never have to answer the question.

It stops at once instead, with no Outro:
- when you press Stop again during the Outro;
- for Stop Recording while you're live (the stream goes on, and the recording gets its Outro added to the file);
- for a pure gameplay recording.

### Why it doesn't lag

- **One encode for every platform.** Kick reuses YouTube's video encode, so adding a platform costs almost nothing.
- **The clean file uses a different chip.** It goes to Intel Quick Sync when the PC has an Intel GPU, leaving the main GPU for the game and the stream.
- **Dynamic Bitrate + reconnect.** On a bad network moment the bitrate dips instead of dropping frames, and the stream reconnects by itself.
- Use a **LAN cable** for the stream PC. Plug the capture card **straight into a USB 3 port** (no hub).

---

## Kick / Twitch title sync (optional)

1. Create an app: Kick (kick.com → Settings → Developer) or Twitch (dev.twitch.tv/console/apps). Redirect URL: `http://localhost:53682/callback`.
2. Copy `Kick-Sync\kick_app.example.json` to `kick_app.json` and paste your Client ID + Client Secret (Twitch: same in `Twitch-Sync`).
3. Double-click `Kick-Sync\Setup-Kick-Sync.bat`, then click **Allow** in the browser.
4. Set the Kick category in OBS: *Tools → Scripts → intro_outro_controls.lua → "Game / category"*.

`settings.json` → `youtube_channel` tells it which YouTube channel's live title to copy.

How it works: create the broadcast as usual in OBS (*Manage Broadcast*) and click Start Streaming. `Stream-Sync\stream_sync.py` finds that YouTube broadcast within a second or two (YouTube already shows it as "upcoming"), and sends its **title**, your **Game / category** and the **#hashtags** from the YouTube title/description to Kick (and Twitch) at once. While you're live it checks YouTube every minute and sends again only if the title or #hashtags changed.

- Hashtags that Kick refuses are skipped (shorter than 2 characters, or only digits). If Kick still refuses the update, it is sent again without the tags, then without the category, so the **title always gets through**.
- **Thumbnail / description**: Kick's and Twitch's APIs have no field for them (Kick's API takes only title, category and tags). Kick makes its thumbnail from your live video. The YouTube description + thumbnail are saved in `Stream-Sync\latest_broadcast.json` / `latest_thumbnail.jpg`.
- YouTube only says "Gaming", not the game, so the Kick category is the *Game / category* box. Change it when you play something else.
- Log: `Stream-Sync\stream_sync.log` (and `Kick-Sync\kick_sync.log`). Check without sending anything: `python Stream-Sync\stream_sync.py check`.

---

## Live Chat dock

*Docks → Live Chat* shows **YouTube chat (top) and Kick chat (below)** in one dock. The sub counts are on the stream itself (see **Live Subs** below).

- `intro_outro_controls.lua` starts a tiny local web server (`Live-Chat\chat_server.py`, `http://localhost:53691`, this PC only) when OBS loads. It stops by itself when OBS closes. YouTube only shows its chat inside a page that comes from a web address, not from a local file, which is why the server is needed.
- **YouTube**: while you stream it checks your channel (`settings.json` → `youtube_channel`) every 15 s until it finds the live broadcast, then loads its chat. It reads YouTube only while you're live, plus once at start.
- **Kick**: kick.com's own popout chat for `settings.json` → `kick_channel` (installer: `--kick-channel`).
- **👁 Viewers** (in each chat's header): how many people watch right now, every 10 s while you stream. YouTube's number is YouTube's own exact "watching now". Kick's comes from Kick's API when `Kick-Sync\kick_app.json` is set up (title sync), otherwise from kick.com's channel page. A number that goes up flashes green, down flashes red. "–" = not live.
- **Live Subs** (on the stream, not in the dock): a *Browser* source "Live Subs" in the Game scene, one line resting on the top edge of the camera border, as wide as the camera (`Live-Chat\live_subs.html?socials=1`, see-through, it reads the numbers from the same local server). The line holds your socials banner (`Overlays\socials.png`, so the separate "Socials" source is hidden) and then YouTube subscribers (YouTube's public number: exact under 1,000, rounded above, e.g. 1.2K), Kick followers, and Kick paid subs once you have any (needs `Kick-Sync\kick_app.json`). A new one pops a green **+1** for a few seconds. The line shrinks a little to stay as wide as the camera when the numbers grow. Checked every 10-60 s while you stream, every 10 min otherwise. Move it like any source, or hide it with its eye. No login is used: Kick's API is asked with your Kick app's own id only, your Kick login is not touched.
- Reading the chat needs no login. To write, you must be signed in to YouTube / Kick inside OBS. If the chat's *Sign in* button doesn't work there, reply from the YouTube / Kick site or app.
- Resize: drag the bar between the chats, or the dock's edge in OBS. ⇆ flips to side by side (YouTube | Kick). Both are remembered. After an update the open dock (and the Live Subs source) reloads itself.
- Live Chat replaces the two docks OBS adds after *Connect Account*: the **YouTube Live Control Panel** and OBS's own YouTube **Chat**. The installer hides them. If they come back after you connect YouTube in a setup, close them with their **X**, or show them again from the *Docks* menu.
- Check it outside OBS: `python Live-Chat\chat_server.py check` prints what the dock would show (broadcast, viewers, subs). `http://localhost:53691/?v=VIDEO_ID&kick=CHANNEL` shows the chat + viewer counts of any live YouTube video / Kick channel, `http://localhost:53691/live_subs.html?kick=CHANNEL` the on-stream counts (`?demo=1` = fake numbers that go up). Log: `Live-Chat\chat_server.log`.

---

## Folder

```
Install.bat / install.py      the installer
settings.json                 made by the installer: channel name, YouTube + Kick channel, Python path, mic
obs-templates/                profile + scene collection templates (no keys, no logins)
Intro-Outro/
  auto_intro_outro.lua        watcher: Intro ends -> game, Outro ends -> stop everything
  intro_outro_controls.lua    Start/Stop events, Kick start/stop, the two questions, Ctrl+Alt+O, starts the helpers
  ask_clean_record.py         the two popup windows (talks to OBS over its WebSocket)
  stop_with_outro.py          makes OBS's Stop Streaming / Stop Recording button play the Outro first
  Add-Intro-Outro.bat/.ps1    drag any video on it: adds your intro + outro
Live-Chat/
  chat_server.py              local web server for the Live Chat dock + Live Subs (finds the live YouTube broadcast, viewers, subs)
  live_chat.html              the dock page: YouTube chat + Kick chat (with 👁 viewers)
  live_subs.html              "Live Subs" on the stream: socials + YouTube subscribers + Kick followers, one line on the cam border
  live_chat_dock.html         what the OBS dock opens: waits for the server, then shows the chat
Kick-Sync/ Twitch-Sync/ Stream-Sync/   title sync
Overlays/ Break-Screens/      your graphics
docs/                         screenshots for this README
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Capture card / webcam is black | Double-click the source in OBS → pick your device. For the card, also set *Audio Output Mode* / custom audio device to its audio. Or plug it in and run `Install.bat` again. |
| PS5 picture black | HDCP off on the PS5 (see above). |
| OBS opens an empty "Untitled", your setups are missing | The installer ran inside another app's sandbox (e.g. started by an AI assistant or a packaged terminal app), so Windows saved the setup in that app's private copy of AppData. The installer now checks this and stops. Double-click `Install.bat` yourself in File Explorer. |
| Stop Streaming stops at once, no Outro | *Tools → Scripts*: `intro_outro_controls.lua` loaded? *Settings → General*: "Show confirmation dialog when stopping streams" and "... when stopping recording" must be ticked (the installer ticks both). Log: `Intro-Outro\stop_with_outro.log`. |
| No popup after Start Streaming | *Tools → Scripts* → both `.lua` files loaded? Is `settings.json` → `python` your `pythonw.exe`? Log: `Intro-Outro\ask_clean_record.log`. |
| "No source has a Clean Recording filter" | The Source Record plugin is missing. Install it and run `Install.bat` again. |
| Clean file not created with NVENC | Source Record lists NVENC as a known issue. Double-click the game source → *Filters → Clean Recording* → Encoder: **x264** (strong CPU) or **QSV** (Intel iGPU, enable it in the BIOS). |
| Kick doesn't go live | Paste the Kick key in the Aitum Multistream dock. In *Tools → Scripts* check that **Kick** is ticked under *Go live on*. |
| Game heard twice (PC Game) | Keep Desktop Audio muted, or untick *Capture Audio* on Game Capture. |
| Live Chat says "Starting live chat..." / "not running" | *Tools → Scripts*: is `intro_outro_controls.lua` loaded? Is `settings.json` → `python` right? Log: `Live-Chat\chat_server.log`. |
| YouTube half stays empty while live | YouTube needs 10-60 s to mark the broadcast live. Check `settings.json` → `youtube_channel`, and run `python Live-Chat\chat_server.py check`. |
| Live Chat dock is tiny or missing | *Docks → Live Chat* to show it, then drag its top edge. A connected YouTube account keeps its own dock layout per profile, so arrange it once in each setup. |

## Privacy

Never in this repo: stream keys, YouTube login tokens, the WebSocket password, Kick/Twitch app secrets and tokens, your videos and graphics (see `.gitignore`). The installer writes the password and keys only to your PC.
