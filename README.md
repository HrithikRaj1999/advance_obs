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

- **Start Streaming** → the stream opens on your Intro video (it waits 12 s on its first frame, because YouTube needs a few seconds before viewers see a new stream; *Tools → Scripts → auto_intro_outro.lua* to change it) → switches to the game by itself → **YouTube + Kick** go live together, sharing one video encode.
- A window asks **"Also save your gameplay?"** (no answer in 30 s = stream + pure gameplay):
  - **Stream + pure gameplay** = the stream as usual, plus a clean file: game picture + game sound only, no camera, mic or overlays. It's made by its own encoder (Intel Quick Sync when your PC has it), so the stream is not slowed, and it stops by itself with the stream.
  - **Only stream** = just go live, no gameplay file.
- **Start Recording** → a window asks **"Camera + mic or pure gameplay?"** (no answer in 20 s = pure gameplay).
  - Camera + mic = the normal OBS recording (game + cam + mic + overlays).
  - Pure gameplay = only the clean file is kept. If the clean file can't start (no picture), the camera recording carries on, so nothing is lost.
- **Live Chat dock**: your **YouTube live chat on top, Kick chat below**, live inside OBS. The YouTube half finds your live broadcast by itself after Start Streaming. Each chat's header shows an **eye 👁 with how many people are watching right now** on that platform (updates every 10 s). Drag the bar between them to resize, or click ⇆ to put them side by side.
- **Live Subs on the stream**: your **YouTube subscribers + Kick followers** (and Kick subs once you have any) in the **top-right corner**, two lines, updating live. A new sub / follower pops a green **+1**.
- **Square face cam with curved corners** and a steady neon blue border, flush in the **top-left corner** (the same in PS5 and PC Game), and right below it, centred: the **YouTube, Instagram and Kick** logos + your name once (same name everywhere).
- **Stop Streaming / Stop Recording** (OBS's own buttons, nothing extra) → the Outro plays first → stream and recording stop by themselves, on every platform. **Ctrl + Alt + O** does the same. Press Stop again during the Outro to stop at once.
- Stopped a recording by hand before the Outro? A copy with the Outro added is saved next to it (needs ffmpeg).
- **Title sync** (optional): the moment you Start Streaming, your YouTube broadcast's title + #hashtags go to Kick (and Twitch) too, so all platforms go live with the same title. Change the title on YouTube while live and Kick follows within a minute.
- Lag protection: Dynamic Bitrate, auto-reconnect (25 tries), and one shared encode for all platforms.
- Layout: game full screen, a square camera with curved corners and a neon border in the top-left corner, your socials (3 logos + your name) right below it, and the live sub counts in the top-right corner. Scenes: **Intro, Game, Break, Outro**. The mic is only in the Game scene, so Intro / Outro / Break never carry your voice.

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

On the stream (Game scene):
┌──────────────────────────────────────────────────────────────────┐
│╭─────────────╮                           ▶ 1,204 SUBSCRIBERS  +1 │   square cam, curved corners, neon border: top-left corner
││             │                               K 310 FOLLOWERS     │   "Live Subs": top-right corner
││   camera    │                                                   │
│╰─────────────╯                                                   │
│ ▶◎K yourname                                                     │   "Socials Row": 3 logos + 1 name
│                               game                               │
│                                                                  │
│                                                                  │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## Install in one click

Everything is set up for you: both OBS profiles, all scenes, sources, filters, audio, encoders, the square cam, socials, sub counts, the popups, the Live Chat panel, OBS as administrator and desktop icons. You don't build any profile by hand.

### Quick start

1. **Get it** into a folder that can stay. In PowerShell (Start → type *PowerShell* → Enter):
   ```powershell
   winget install Git.Git
   ```
   Close PowerShell, open it again, then:
   ```powershell
   git clone https://github.com/HrithikRaj1999/advance_obs.git C:\advance_obs
   ```
   (No Git? Green **Code** button → *Download ZIP*, unzip to `C:\advance_obs`. That works too, it just can't update itself.)
   Moved the folder later? Run the installer again.
2. **Plug in** your capture card (for PS5) and webcam, so the installer finds them.
3. **Double-click `Install.bat`** (in File Explorer). Windows asks *"Do you want to allow this app to make changes to your device?"* → **Yes**. That one Yes runs the installer as **administrator**, so it never asks again.
   - *"Windows protected your PC"* (a file from the internet)? Click **More info → Run anyway**.
4. **Wait** while the window does the chores by itself (the log at the bottom shows each one):
   - **newest files**: a git clone gets the latest version from GitHub first
   - **missing programs**: OBS Studio, Python, FFmpeg are installed one after the other (winget)
5. **Tick what you want**, check the fields (most are filled in by themselves), click **Install**. The 2 OBS plugins are downloaded and installed then.
6. Open OBS with the new desktop icon **"OBS - PS5"** or **"OBS - PC Game"** and do the 1-2 **last steps** the installer shows (below).

```mermaid
flowchart LR
    A[git clone or<br>Download ZIP] --> B[Double-click<br>Install.bat]
    B --> C[Windows: allow?<br>Yes = admin]
    C --> D[Window gets newest files,<br>installs OBS / Python / FFmpeg]
    D --> E{Tick what<br>you want}
    E --> F[Install: plugins +<br>both setups]
    F --> G[Desktop icons<br>OBS - PS5 / PC Game]
    G --> H[Last steps:<br>YouTube Connect Account,<br>Kick key if empty]
    H --> I[Go live]
```

**Update later:** double-click `Install.bat` again. It gets the newest files from GitHub, then click **Install**: your YouTube login, keys and channels are kept.

### The installer window, tick by tick

![The installer window](docs/installer.png)

| Section | Tick / field | What it does |
|---|---|---|
| **1. What this PC needs** | (no tick, it only checks) | OBS Studio 33+, Python 3.9+, FFmpeg, the 2 plugins, your graphics card (→ encoders: NVIDIA NVENC p7, AMD, Intel or CPU), administrator rights, is OBS open. Missing OBS / Python / FFmpeg (or OBS older than 33) are **installed by themselves** when the window opens (`winget`, one after the other; each row also has its own button). Plugins say *downloads at Install*: the tested builds come from the authors' GitHub releases, checksum checked. |
| **2. PS5 setup** | ☑ **Install the PS5 setup** | Profile + scenes "PS5": PS5 → capture card → this PC at **1920x1080 60 fps**, uncompressed, colour range Full, **no colour filters** (the PS5's original picture), PS5 game sound from the card. |
| | Capture card + **Detect** | Found by itself. Green = the card and the mode it gets. **Red = no card found: Install is blocked** while PS5 is ticked. Plug the card into a blue USB 3 port on the back of the PC (no hub), turn the PS5 on, click **Detect**. Or untick PS5. |
| | Mic (PS5) | The mic used in the PS5 setup (Game scene only). |
| **3. PC Game setup** | ☑ **Install the PC Game setup** (ticked by default) | Profile + scenes "PC Game": **Game Capture** (any fullscreen game) with **Display Capture** as fallback for games it can't hook. **Records at your main monitor's full size** (e.g. 2560x1440, max 4K), streams at 1080p. |
| | Mic (PC Game) | The mic used in the PC Game setup. |
| **4. Folders** | Recordings / Clean gameplay | Where OBS recordings (camera + mic) and the clean gameplay files (game only) go. |
| **5. YouTube** | ☑ **Go live on YouTube** | YouTube is OBS's main stream (**12000 kbps**, 1080p60). Unticked = no YouTube stream, chat, count or logo. |
| | Channel link or @handle | Paste your channel link (`https://youtube.com/@name`) or `@name`. Used for the chat, the subscriber count and the title sync. |
| | Name on stream | The name under the YouTube logo above your cam. |
| | Stream URL | Filled in (`rtmps://a.rtmps.youtube.com:443/live2`). Change only if YouTube gives you another one. |
| | Stream key *(optional)* | **Empty is best**: in OBS click *Settings → Stream → Connect Account* once (then titles, Manage Broadcast and the chat work). Or paste the key from *YouTube Studio → Create → Go live → Stream*. |
| | ☑ YouTube chat in the Live Chat panel | The YouTube half of the Live Chat panel. |
| **6. Kick** | ☑ **Go live on Kick** | Kick goes live together with YouTube, with its **own encode at 8000 kbps** (Kick's max). With YouTube unticked, Kick becomes OBS's main stream. Unticked = no Kick stream, chat, count or logo. |
| | Channel link or name | `https://kick.com/name` or `name`. Used for the chat and the follower count. |
| | Stream URL | Filled in with Kick's ingest server. Change it if your Kick dashboard shows another one. |
| | Stream key | From Kick: *Creator Dashboard → Settings → Stream URL & Key*. Empty = paste it in OBS later. |
| | ☑ Kick chat in the Live Chat panel | The Kick half of the Live Chat panel. |
| **7. You on stream** | Channel name | Shown on the popups. |
| | Instagram name *(optional)* | The name next to the Instagram logo on the stream. |
| | Webcam | The square face cam (top left, curved corners, neon border). |
| **8. Options** | OBS opens with | Which setup OBS starts in. |
| | ☑ Run OBS as administrator | Needed when your games run as administrator (otherwise Game Capture shows black). The desktop icons then open OBS as admin with no prompt. |
| | ☑ Desktop icons | "OBS - PS5" / "OBS - PC Game". |
| | ☐ Start clean | Zips your old OBS settings (to `D:\OBS-Backups` or *Documents\OBS-Backups*), then removes them, so OBS has only the new setups. |

Stream keys you type go only into OBS's own config files on this PC. They are never shown, logged or uploaded. A key already saved in OBS is kept when you leave the field empty.

### What the installer sets up for you

| | PS5 | PC Game |
|---|---|---|
| Canvas / recording | 1920x1080 60 fps | your monitor's size (e.g. 2560x1440), 60 fps |
| Stream | YouTube 12000 kbps + Kick 8000 kbps (own encode), 1080p | the same, rescaled to 1080p (Lanczos) |
| Recording | NVENC CQP 16, preset p7 (or your GPU's best) | the same |
| Clean gameplay file | the card's picture + PS5 sound, 320 kbps | the game only (Game Feed scene) + game sound, 320 kbps |
| Scenes | Intro, Game, Break, Outro: square cam + border, socials row, Live Subs, mic only in Game | the same |
| Also | the 2 popups, Stop = Outro first, Ctrl+Alt+O, WebSocket, Live Chat panel, OBS above normal priority, no Windows audio ducking | the same |

It backs up every OBS file it changes to `%APPDATA%\obs-studio\advance_obs_backups\<date>`. Run it again any time (new PC, moved folder, new capture card): your YouTube login and keys are kept.

### Last steps (only what a script can't do)

1. **YouTube**: open OBS (desktop icon) → *Settings → Stream → **Connect Account*** → sign in. Once per setup. (Skip it if you pasted a YouTube key.)
2. **Kick** (only if you left the key empty): *Docks → Aitum Multistream →* Kick (gear) → paste the key. (Kick alone: *Settings → Stream → Stream Key*.)
3. **PS5**: *Settings → System → HDMI*: **HDCP off**, Video Output **1080p**, HDR **off**, RGB Range **Full**.

### Your setup stays in the templates by itself

The scenes come from `obs-templates\collection_ps5.json` / `collection_pc.json`: a copy of a tuned, working setup (every source, filter, volume, position, audio track, script setting) with the PC-specific parts (device ids, folders, names) left as `{{...}}` blanks that the installer fills in.

**You don't have to update them by hand.** Every time OBS closes, `Live-Chat\chat_server.py` (started by OBS) runs `export_setup.py`, which copies your current PS5 / PC Game setup into those two files (only when something changed). Keys and logins are never in them. Commit + push the folder and the next PC gets exactly your setup. Off: `"auto_export": false` in `settings.json`. By hand: `py -3 -I export_setup.py`.

### What you need (the installer gets it for you)

| Needed | Why | How it gets there |
|--------|-----|--------|
| Windows 10 / 11 with `winget` (*App Installer*, built into Windows 11) | | |
| **OBS Studio 33+** (tested on 33.0.3) | the app | installed / updated by the window (winget), or https://obsproject.com (no need to open it first) |
| **Python 3.9+** | the popups, title sync, installer | installed by the window (winget), or https://www.python.org/downloads/ (tick **"Add python.exe to PATH"**) |
| **Source Record** plugin 0.5.0 | clean gameplay files | downloaded at Install from [its GitHub release](https://github.com/exeldro/obs-source-record/releases/tag/0.5.0) (checksum checked). Page: https://obsproject.com/forum/resources/source-record.1285/ |
| **Aitum Multistream** plugin 1.0.9 | Kick next to YouTube | downloaded at Install from [its GitHub release](https://github.com/Aitum/obs-aitum-multistream/releases/tag/1.0.9) (checksum checked). Page: https://obsproject.com/forum/resources/aitum-multistream.1991/ |
| FFmpeg | adds the Outro to recordings you stop by hand | installed by the window (winget), or `winget install Gyan.FFmpeg` |
| A capture card (PS5) | PS5 picture | any UVC card, e.g. a USB 3.0 MS2130 card or an Elgato 4K X |

**Offline / no download allowed:** put the two plugin zips (`source-record-…-windows-OBS33.zip`, `aitum-multistream-…-windows-programdata.zip` from the links above) in a folder named `Prerequisites` next to `Install.bat`. The installer uses them first. Already installed plugins are kept as they are.

### Console / automation

`Install.bat --yes` takes the saved / detected choices, no window. With options, e.g.:
`Install.bat --yes --setups ps5,pc --stream-to youtube,kick --youtube @name --kick-channel name --rec-dir D:\YT --clean-dir D:\Clean_Gameplay --mic-ps5 "Microphone (Audio Array AM-C1 Device)" --mic-pc webcam`
(all options are at the top of `install.py`; keys: environment variables `AO_YT_KEY` / `AO_KICK_KEY`). `installer.ps1 -Silent` does the same through the window's script. God Mode (2 PCs, `--setups god`) is console only. The mic is only in the Game scene (never on Intro / Outro / Break): `webcam` (the webcam's own mic), `default`, or a mic's name.

### Your own branding

Drop your files here (same names), then run `Install.bat` again:

| File | Used for |
|------|----------|
| `Intro-Outro\<anything>Intro<anything>.mp4` | Intro video (if missing, a simple card with your channel name is made with ffmpeg) |
| `Intro-Outro\<anything>Outro<anything>.mp4` | Outro video |
| `Overlays\socials.png` | the old one-line socials banner (460 x 56 px), hidden; only used by "Socials Row" when settings.json has no Instagram / YouTube names |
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
  A[Start Streaming] --> B0[Cut to Intro, held on its first frame<br/>until YouTube shows the stream, 12 s]
  B0 --> B[Intro video plays]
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

- The installer adds it when *YouTube chat* and / or *Kick chat in the Live Chat panel* is ticked (sections 5 and 6). With your channels filled in, it shows the chats by itself when you go live; only one ticked = that chat gets the whole panel. A chat without its channel shows a short guide (run `Install.bat`, type the channel, Install). Hide the panel any time: *Docks* → untick **Live Chat** (or untick both chat boxes in the installer). New channels show up in an open panel by itself.

- `intro_outro_controls.lua` starts a tiny local web server (`Live-Chat\chat_server.py`, `http://localhost:53691`, this PC only) when OBS loads. It stops by itself when OBS closes. YouTube only shows its chat inside a page that comes from a web address, not from a local file, which is why the server is needed.
- **YouTube**: while you stream it checks your channel (`settings.json` → `youtube_channel`) every 15 s until it finds the live broadcast, then loads its chat. It reads YouTube only while you're live, plus once at start.
- **Kick**: kick.com's own popout chat for `settings.json` → `kick_channel` (installer: `--kick-channel`).
- **👁 Viewers** (in each chat's header): how many people watch right now, every 10 s while you stream. YouTube's number is YouTube's own exact "watching now". Kick's comes from Kick's API when `Kick-Sync\kick_app.json` is set up (title sync), otherwise from kick.com's channel page. A number that goes up flashes green, down flashes red. "–" = not live.
- **Live Subs** (on the stream, not in the dock): a *Browser* source "Live Subs" in the top-right corner of the Game scene (`Live-Chat\live_subs.html`, 640 x 160, see-through, it reads the numbers from the same local server). Two lines: YouTube subscribers (YouTube's public number: exact under 1,000, rounded above, e.g. 1.2K), then Kick followers (+ Kick paid subs once you have any; needs `Kick-Sync\kick_app.json`). A new one pops a green **+1** for a few seconds. The block shrinks a little if the numbers grow past its box. Checked every 10-60 s while you stream, every 10 min otherwise. Move it like any source, or hide it with its eye. No login is used: Kick's API is asked with your Kick app's own id only, your Kick login is not touched.
- **Square cam + Socials Row** (Game scene, top-left corner): the Webcam has two filters, *Circle Crop* (a centred square: crop 280 left / 280 right; to move the view sideways change Left/Right and keep the sum 560) and *Circle Mask* (the curved corners, `Overlays\cam_square_mask.png`). The cam is 306 px on a 1080p canvas. *Webcam Ring* (`Overlays\cam_frame.html`, 384 x 384, scaled to fit) is the neon blue border around it, flush with the screen edges, its outer top-left corner filled so no game shows there. It is still: drawn once, no movement, no flicker (`?color=00f0ff` = another neon colour, `?color=all` = many; `?glow=0` = no glow; `?r=36` = corner curve; `?w=10` = thickness); the old rectangle *Webcam Border* is hidden. Want the round look back? `cam_circle_mask.png` + `cam_ring.html` are still in `Overlays\`. *Socials Row* (`Overlays\socials.html?ig=NAME&yt=NAME&kick=NAME`, 364 x 56, scaled the same way) sits centred just below the cam: when the names are the same (case aside) it shows the 3 logos + the name once, otherwise each logo with its own name (`&full=1` forces that, `&stack=1` = one per line); the installer takes the names from `settings.json` (`instagram`, `youtube_name`, `kick_channel`).
- Reading the chat needs no login. To write, you must be signed in to YouTube / Kick inside OBS. If the chat's *Sign in* button doesn't work there, reply from the YouTube / Kick site or app.
- Resize: drag the bar between the chats, or the dock's edge in OBS. ⇆ flips to side by side (YouTube | Kick). Both are remembered. After an update the open dock (and the Live Subs source) reloads itself.
- Live Chat replaces the two docks OBS adds after *Connect Account*: the **YouTube Live Control Panel** and OBS's own YouTube **Chat**. The installer hides them. If they come back after you connect YouTube in a setup, close them with their **X**, or show them again from the *Docks* menu.
- Check it outside OBS: `python Live-Chat\chat_server.py check` prints what the dock would show (broadcast, viewers, subs). `http://localhost:53691/?v=VIDEO_ID&kick=CHANNEL` shows the chat + viewer counts of any live YouTube video / Kick channel, `http://localhost:53691/live_subs.html?kick=CHANNEL` the on-stream counts (`?demo=1` = fake numbers that go up). Log: `Live-Chat\chat_server.log`.

---

## Folder

```
Install.bat                   double-click: the installer window (installer.ps1); with options: the console installer
installer.ps1                 the installer window (checks, winget installs, your choices, log)
install.py                    the installer engine (writes OBS's profiles, scenes, plugins, docks, admin tasks, icons)
export_setup.py               copies this PC's OBS setup into obs-templates (runs by itself when OBS closes)
settings.json                 made by the installer: channel names, folders, Python path, mic per setup, Live Chat on/off
obs-templates/                collection_ps5.json + collection_pc.json (scenes), basic.ini + service.json (profile); no keys, no logins
Intro-Outro/
  auto_intro_outro.lua        watcher: Intro waits for YouTube, Intro ends -> game, Outro ends -> stop everything
  intro_outro_controls.lua    Start/Stop events, Kick start/stop, the two questions, Ctrl+Alt+O, starts the helpers
  ask_clean_record.py         the two popup windows (talks to OBS over its WebSocket)
  stop_with_outro.py          makes OBS's Stop Streaming / Stop Recording button play the Outro first
  Add-Intro-Outro.bat/.ps1    drag any video on it: adds your intro + outro
Live-Chat/
  chat_server.py              local web server for the Live Chat dock + Live Subs (finds the live YouTube broadcast, viewers, subs)
  live_chat.html              the dock page: YouTube chat + Kick chat (with 👁 viewers)
  live_subs.html              "Live Subs" on the stream: YouTube subscribers + Kick followers, top-right corner
  live_chat_dock.html         what the OBS dock opens: waits for the server, then shows the chat
Kick-Sync/ Twitch-Sync/ Stream-Sync/   title sync
Overlays/ Break-Screens/      your graphics; cam_frame.html (square cam border), cam_square_mask.png, socials.html; cam_ring.html + cam_circle_mask.png (the older round look)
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
| PC game not captured, OBS log says `could not open process` | The game is set to *Run as administrator*, so OBS must be too. The installer sets that up (Windows asks once); open OBS with the desktop icons "OBS - <setup>". Again by hand: `Intro-Outro\Setup-OBS-Admin.ps1` (`-Undo` removes it). |
| PC Game shows the other monitor / black | `Intro-Outro\screen_watch.py` keeps Display Capture on the main monitor (the one with the taskbar at 0,0) while OBS runs. Log: `Intro-Outro\screen_watch.log`. |

**Recording size.** PC Game records at your main monitor's size (e.g. 2560x1440, at most 3840x2160) and keeps
it in step if the monitor changes; streams are scaled to 1080p (YouTube: *Settings → Output → Streaming →
Rescale Output*, Kick: by the script). PS5 records what the capture card sends (1080p60).
| Live Chat says "Starting live chat..." / "not running" | *Tools → Scripts*: is `intro_outro_controls.lua` loaded? Is `settings.json` → `python` right? Log: `Live-Chat\chat_server.log`. |
| YouTube half stays empty while live | YouTube needs 10-60 s to mark the broadcast live. Check `settings.json` → `youtube_channel`, and run `python Live-Chat\chat_server.py check`. |
| Live Chat dock is tiny or missing | *Docks → Live Chat* to show it, then drag its top edge. A connected YouTube account keeps its own dock layout per profile, so arrange it once in each setup. |

## Privacy

Never in this repo: stream keys, YouTube login tokens, the WebSocket password, Kick/Twitch app secrets and tokens, your videos and graphics (see `.gitignore`). The installer writes the password and keys only to your PC.
