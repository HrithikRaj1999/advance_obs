-- ADVANCE OBS auto intro/outro for OBS (Tools -> Scripts) - PART 1 of 2: the "watcher".
-- Load BOTH scripts in Tools -> Scripts:
--   auto_intro_outro.lua     (this one)  watches the videos on a timer:
--       * Stream starting -> the Intro waits on its first frame until YouTube shows the stream (12 s)
--       * Intro video ends -> switches to your game scene (first scene that isn't Intro/Outro)
--       * Outro video ends -> stops the stream and the recording
--       * Recording stopped by hand without the Outro -> a copy "<name> (with outro).mp4" is made
--       * "Pure gameplay" recording stopped -> the camera copy is deleted (after a check of the clean file)
--   intro_outro_controls.lua             reacts to buttons:
--       * Start Streaming / Start Recording -> cuts to the "Intro" scene before the first frame
--       * Hotkey "End with Outro" (or click the Outro scene) -> Outro plays
--
-- WHY TWO SCRIPTS: OBS runs a Lua timer on its video thread while holding this script's lock.
-- Switching scenes from there waits for the OBS window (UI thread), and the scene switch makes
-- the UI thread call every frontend-event callback. If that callback lived in THIS script it
-- would wait for the lock the timer is holding -> both threads wait forever -> OBS "Not
-- Responding". So this script must NEVER register frontend events or hotkeys; those live in
-- intro_outro_controls.lua, which has its own lock.

obs = obslua

local INTRO_SCENE, OUTRO_SCENE = "Intro", "Outro"
local INTRO_MEDIA, OUTRO_MEDIA = "Intro Video", "Outro Video"
local CHECK_MS = 250
local JOIN_TOOL = script_path() .. "Add-Intro-Outro.ps1"

local stop_after_outro = true
local fix_missed_outro = true

local was_recording = false
local outro_played = false
-- a video only counts as "ended" after we have seen it playing in its scene
local intro_armed, outro_armed = false, false
-- a missing/unreadable video never plays: after NO_VIDEO_MS the scene moves on anyway
local NO_VIDEO_MS = 3000
local intro_wait, outro_wait = 0, 0

-- WAIT BEFORE THE INTRO: YouTube shows a new stream to viewers only about 5-15 s after OBS has
-- connected, so an Intro that plays at once is over before anyone sees it. When the Intro comes
-- up because a STREAM is starting, it is held on its first frame until the stream has been live
-- for intro_delay_s seconds, then it plays. Not for a recording-only Intro, and not when the
-- Intro scene is clicked in the middle of a stream. Only media calls happen here (no frontend
-- calls), so this is safe on the timer thread.
local intro_delay_s = 12
local NO_STREAM_MS = 8000            -- held but no stream came up (start failed / Intro clicked): play
local MID_STREAM_MS = 5000           -- Intro clicked this long after going live: no wait
local prev_scene = nil
local was_streaming = false
local stream_since = nil             -- ms when the stream became active
local hold_since = nil               -- ms when the Intro was put on hold (nil = not held)

local function now_ms()
    return obs.os_gettime_ns() / 1000000
end

local function with_source(name, fn)
    local src = obs.obs_get_source_by_name(name)
    if src == nil then return end
    fn(src)
    obs.obs_source_release(src)
end

local function hold_intro_frame()
    with_source(INTRO_MEDIA, function(src)
        obs.obs_source_media_play_pause(src, true)
        obs.obs_source_media_set_time(src, 0)
    end)
end

local function no_video(st)
    return st == nil or st == obs.OBS_MEDIA_STATE_NONE or st == obs.OBS_MEDIA_STATE_ERROR
end

local function current_scene_name()
    local src = obs.obs_frontend_get_current_scene()
    if src == nil then return nil end
    local name = obs.obs_source_get_name(src)
    obs.obs_source_release(src)
    return name
end

local function switch_to(name)
    if name == nil or name == current_scene_name() then return end
    local src = obs.obs_get_source_by_name(name)
    if src ~= nil then
        obs.obs_frontend_set_current_scene(src)
        obs.obs_source_release(src)
    end
end

local function game_scene_name()
    -- "Game" when there is one; else the first scene that isn't Intro / Outro / Break / "Game Feed" (the
    -- PC Game helper scene with Game Capture over Display Capture: no cam, no overlays)
    local scenes = obs.obs_frontend_get_scenes()
    local found, has_game = nil, false
    if scenes ~= nil then
        for _, s in ipairs(scenes) do
            local n = obs.obs_source_get_name(s)
            if n == "Game" then has_game = true end
            if found == nil and n ~= INTRO_SCENE and n ~= OUTRO_SCENE and n ~= "Break" and n ~= "Game Feed" then
                found = n
            end
        end
        obs.source_list_release(scenes)
    end
    if has_game then return "Game" end
    return found
end

local function media_state(name)
    local src = obs.obs_get_source_by_name(name)
    if src == nil then return nil end
    local state = obs.obs_source_media_get_state(src)
    obs.obs_source_release(src)
    return state
end

-- Start a program with NO window at all (os.execute always flashes a console window, and
-- "start /min" left a PowerShell window on the taskbar after every stream). Uses Windows'
-- CreateProcessW with CREATE_NO_WINDOW through LuaJIT's FFI; returns right away.
local ffi = require("ffi")
ffi.cdef[[
typedef struct {
    uint32_t cb; void *lpReserved; void *lpDesktop; void *lpTitle;
    uint32_t dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
    uint16_t wShowWindow, cbReserved2; void *lpReserved2;
    void *hStdInput, *hStdOutput, *hStdError;
} CIW_STARTUPINFOW;
typedef struct { void *hProcess, *hThread; uint32_t dwProcessId, dwThreadId; } CIW_PROCESS_INFORMATION;
int MultiByteToWideChar(uint32_t cp, uint32_t flags, const char *s, int n, uint16_t *w, int wn);
int CreateProcessW(const uint16_t *app, uint16_t *cmd, void *pa, void *ta, int inherit,
    uint32_t flags, void *env, const uint16_t *dir, CIW_STARTUPINFOW *si, CIW_PROCESS_INFORMATION *pi);
int CloseHandle(void *h);
uint32_t GetLastError(void);
]]
local CP_UTF8, CREATE_NO_WINDOW, STARTF_USESHOWWINDOW = 65001, 0x08000000, 0x1

local function run_hidden(cmdline)
    local n = ffi.C.MultiByteToWideChar(CP_UTF8, 0, cmdline, -1, nil, 0)
    local wcmd = ffi.new("uint16_t[?]", n)
    ffi.C.MultiByteToWideChar(CP_UTF8, 0, cmdline, -1, wcmd, n)
    local si = ffi.new("CIW_STARTUPINFOW")
    si.cb = ffi.sizeof(si)
    si.dwFlags = STARTF_USESHOWWINDOW
    si.wShowWindow = 0 -- SW_HIDE
    local pi = ffi.new("CIW_PROCESS_INFORMATION")
    if ffi.C.CreateProcessW(nil, wcmd, nil, nil, 0, CREATE_NO_WINDOW, nil, nil, si, pi) == 0 then
        obs.script_log(obs.LOG_WARNING, "Could not start hidden process, error " .. ffi.C.GetLastError())
        return false
    end
    ffi.C.CloseHandle(pi.hThread)
    ffi.C.CloseHandle(pi.hProcess)
    return true
end

local function append_outro(path)
    if path == nil or path == "" then return end
    path = path:gsub("/", "\\")
    local cmd = 'powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "'
        .. JOIN_TOOL:gsub("/", "\\") .. '" -NoPause -OutroOnly "' .. path .. '"'
    obs.script_log(obs.LOG_INFO, "Recording stopped without the Outro, adding it (in the background) to " .. path)
    run_hidden(cmd)
end

-- PURE GAMEPLAY recordings (chosen in the "What do you want to record?" window, see
-- ask_clean_record.py): the clean file is the one kept. OBS's own camera + mic recording keeps going
-- quietly (no "Paused" in OBS since 2026-12-17). When recording stops, ask_clean_record.py --drop-camera
-- (hidden) deletes that camera copy, but only once it has checked that the clean file is as long as the
-- recording. The flag file holds the clean file's path ("clean=...").
local PURE_FLAG = (os.getenv("TEMP") or ".") .. "\\cryptic_pure_gameplay.flag"
local PURE_HELPER = script_path() .. "ask_clean_record.py"

local function file_size(path)
    local f = io.open(path, "rb")
    if f == nil then return nil end
    local n = f:seek("end")
    f:close()
    return n
end

local function pythonw_path()
    -- settings.json "python" (pythonw.exe), written by the installer; only obs_data calls (timer-safe)
    local cfg = obs.obs_data_create_from_json_file(script_path() .. "../settings.json")
    if cfg == nil then return nil end
    local p = obs.obs_data_get_string(cfg, "python")
    obs.obs_data_release(cfg)
    if p ~= nil and p ~= "" and file_size(p) ~= nil then return p end
    return nil
end

local function drop_camera_copy(path, clean)
    local py = pythonw_path()
    if py == nil or clean == nil or clean == "" then
        obs.script_log(obs.LOG_WARNING, "Pure gameplay: camera copy kept (no Python or no clean file to check): " .. path)
        return
    end
    local cmd = '"' .. py:gsub("/", "\\") .. '" -I "' .. PURE_HELPER:gsub("/", "\\") .. '" --drop-camera "'
        .. path:gsub("/", "\\") .. '" --clean "' .. clean:gsub("/", "\\") .. '"'
    if run_hidden(cmd) then
        obs.script_log(obs.LOG_INFO, "Pure gameplay: checking the clean file, then deleting the camera copy "
            .. path .. " (log Intro-Outro\\ask_clean_record.log)")
    end
end

-- BACKUP SOUND FOR THE CLEAN FILE (PC Game, 2026-12-17). Source Record encodes the WHOLE mix of its track
-- (6), so track 6 holds only Game Capture's own game sound (a 2nd copy = echo). When Game Capture has no
-- game hooked (a game it can't hook, alt-tab, a settings change), that sound stops and the clean file would
-- be silent. "Game Sound Backup" (PC sound, track 6 only, no filters) is then switched ON, and OFF again
-- 2 s after the hook (Game Capture's sound needs ~2 s to start). Only a mute flag changes here.
local GAME_CAPTURE, BACKUP_SOUND = "Game Capture", "Game Sound Backup"
local BACKUP_DELAY_MS = 2000
local hooked_since = nil
local backup_tick = 0
local warned_no_proc = false

local function game_hooked()
    local hooked = false
    with_source(GAME_CAPTURE, function(gc)
        local cd = obs.calldata_create()
        if obs.proc_handler_call(obs.obs_source_get_proc_handler(gc), "get_hooked", cd) then
            hooked = obs.calldata_bool(cd, "hooked")
        elseif not warned_no_proc then
            warned_no_proc = true
            obs.script_log(obs.LOG_WARNING, "Clean sound: Game Capture can't report its hook (get_hooked) - backup PC sound stays on")
        end
        obs.calldata_destroy(cd)
    end)
    return hooked
end

local function watch_backup_sound()
    backup_tick = backup_tick + 1
    if backup_tick % 2 ~= 0 then return end                 -- every 500 ms
    with_source(BACKUP_SOUND, function(fb)
        if game_hooked() then
            hooked_since = hooked_since or now_ms()
        else
            hooked_since = nil
        end
        local mute = hooked_since ~= nil and now_ms() - hooked_since >= BACKUP_DELAY_MS
        if obs.obs_source_muted(fb) ~= mute then
            obs.obs_source_set_muted(fb, mute)
            obs.script_log(obs.LOG_INFO, mute and "Clean sound: Game Capture has the game - backup PC sound off"
                or "Clean sound: Game Capture has no game - backup PC sound on")
        end
    end)
end

local function check()
    local streaming = obs.obs_frontend_streaming_active()
    local recording = obs.obs_frontend_recording_active()

    watch_backup_sound()

    if recording and not was_recording then outro_played = false end

    local scene = current_scene_name()

    if was_recording and not recording then
        local pure = io.open(PURE_FLAG, "rb")
        if pure ~= nil then
            -- pure gameplay: no outro, and the camera copy goes away (once the clean file is checked)
            local txt = pure:read("*a") or ""
            pure:close()
            os.remove(PURE_FLAG)
            local clean = txt:match("clean=([^\r\n]+)")
            local path = obs.obs_frontend_get_last_recording()
            if path ~= nil and path ~= "" then
                drop_camera_copy(path, clean)
            end
        elseif not outro_played and scene == OUTRO_SCENE then
            -- stopped while the Outro was playing (Stop pressed again to cut it short): it already has it
            obs.script_log(obs.LOG_INFO, "Recording stopped during the Outro: kept as it is")
        elseif not outro_played and fix_missed_outro then
            -- recording stopped by hand before the outro finished -> add the outro to the file
            append_outro(obs.obs_frontend_get_last_recording())
        end
    end
    was_recording = recording

    if streaming and not was_streaming then stream_since = now_ms() end
    if not streaming then stream_since = nil end
    was_streaming = streaming

    if scene == INTRO_SCENE and scene ~= prev_scene then
        -- the Intro just came up: hold it if a stream is starting
        local st = media_state(INTRO_MEDIA)
        local record_only = recording and not streaming
        local mid_stream = stream_since ~= nil and now_ms() - stream_since >= MID_STREAM_MS
        if intro_delay_s > 0 and not record_only and not mid_stream and not no_video(st) then
            hold_since = now_ms()
            hold_intro_frame()
            obs.script_log(obs.LOG_INFO, string.format(
                "Intro waits %d s after going live (YouTube needs a few seconds to show the stream)", intro_delay_s))
        end
    end
    if scene ~= INTRO_SCENE then hold_since = nil end
    prev_scene = scene

    if hold_since ~= nil then
        local st = media_state(INTRO_MEDIA)
        local t = now_ms()
        local live_long_enough = stream_since ~= nil and t - stream_since >= intro_delay_s * 1000
        local no_stream = stream_since == nil and t - hold_since >= NO_STREAM_MS
        if live_long_enough or no_stream or no_video(st) then
            hold_since = nil
            intro_armed, intro_wait = false, 0
            with_source(INTRO_MEDIA, function(src) obs.obs_source_media_restart(src) end)
            obs.script_log(obs.LOG_INFO, "Intro plays now")
        elseif st == obs.OBS_MEDIA_STATE_PLAYING then
            -- "restart when the scene becomes active" started it again: keep it on the first frame
            hold_intro_frame()
        end
    elseif scene == INTRO_SCENE then
        local st = media_state(INTRO_MEDIA)
        if st == obs.OBS_MEDIA_STATE_PLAYING then
            intro_armed, intro_wait = true, 0
        elseif st == obs.OBS_MEDIA_STATE_ENDED and intro_armed then
            intro_armed = false
            switch_to(game_scene_name())
        elseif not intro_armed and no_video(st) then
            -- no Intro video (file missing or unreadable): go to the game instead of waiting forever
            intro_wait = intro_wait + CHECK_MS
            if intro_wait >= NO_VIDEO_MS then
                intro_wait = 0
                obs.script_log(obs.LOG_WARNING, "Intro video missing/unreadable, switching to the game scene")
                switch_to(game_scene_name())
            end
        end
    else
        intro_armed, intro_wait = false, 0
    end

    if scene == OUTRO_SCENE then
        local st = media_state(OUTRO_MEDIA)
        local ended = false
        if st == obs.OBS_MEDIA_STATE_PLAYING then
            outro_armed, outro_wait = true, 0
        elseif st == obs.OBS_MEDIA_STATE_ENDED and outro_armed then
            ended = true
        elseif not outro_armed and no_video(st) then
            outro_wait = outro_wait + CHECK_MS
            if outro_wait >= NO_VIDEO_MS then
                obs.script_log(obs.LOG_WARNING, "Outro video missing/unreadable, ending now")
                ended = true
            end
        end
        if ended then
            outro_armed, outro_wait = false, 0
            outro_played = true
            if stop_after_outro then
                -- these two only queue a request to the UI thread, they don't wait for it
                if streaming then obs.obs_frontend_streaming_stop() end
                if recording then obs.obs_frontend_recording_stop() end
            end
        end
    else
        outro_armed, outro_wait = false, 0
    end
end

function script_description()
    return "<b>Advance OBS - part 1: watcher</b><br>" ..
        "Switches to your game scene when the Intro ends and stops the stream/recording when the " ..
        "Outro ends.<br><b>Also load <i>intro_outro_controls.lua</i></b> (Intro on start + " ..
        "<i>End with Outro</i> hotkey)."
end

function script_properties()
    local p = obs.obs_properties_create()
    obs.obs_properties_add_bool(p, "stop_after_outro", "Stop stream/recording when Outro ends")
    obs.obs_properties_add_bool(p, "fix_missed_outro", "If I stop recording without the Outro, add it to the file")
    obs.obs_properties_add_int_slider(p, "intro_delay_s",
        "Wait before the Intro when the stream starts (seconds; YouTube needs ~10 s to show a new stream, 0 = no wait)",
        0, 30, 1)
    return p
end

function script_defaults(settings)
    obs.obs_data_set_default_bool(settings, "stop_after_outro", true)
    obs.obs_data_set_default_bool(settings, "fix_missed_outro", true)
    obs.obs_data_set_default_int(settings, "intro_delay_s", 12)
end

function script_update(settings)
    stop_after_outro = obs.obs_data_get_bool(settings, "stop_after_outro")
    fix_missed_outro = obs.obs_data_get_bool(settings, "fix_missed_outro")
    intro_delay_s = obs.obs_data_get_int(settings, "intro_delay_s")
end

function script_load(settings)
    obs.timer_add(check, CHECK_MS)
end

function script_unload()
    obs.timer_remove(check)
end
