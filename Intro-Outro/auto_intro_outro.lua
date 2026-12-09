-- ADVANCE OBS auto intro/outro for OBS (Tools -> Scripts) - PART 1 of 2: the "watcher".
-- Load BOTH scripts in Tools -> Scripts:
--   auto_intro_outro.lua     (this one)  watches the videos on a timer:
--       * Intro video ends -> switches to your game scene (first scene that isn't Intro/Outro)
--       * Outro video ends -> stops the stream and the recording
--       * Recording stopped by hand without the Outro -> a copy "<name> (with outro).mp4" is made
--       * "Pure gameplay" recording stopped -> the paused camera copy is deleted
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
    local scenes = obs.obs_frontend_get_scenes()
    local found = nil
    if scenes ~= nil then
        for _, s in ipairs(scenes) do
            local n = obs.obs_source_get_name(s)
            if found == nil and n ~= INTRO_SCENE and n ~= OUTRO_SCENE then found = n end
        end
        obs.source_list_release(scenes)
    end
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
-- ask_clean_record.py): OBS's own camera + mic recording was paused right after it began and only
-- the clean file ran. When recording stops, that paused camera copy is deleted - but only if it is
-- small (a few seconds); a big one means it was resumed on purpose, so it is kept.
local PURE_FLAG = (os.getenv("TEMP") or ".") .. "\\cryptic_pure_gameplay.flag"
local CAMERA_COPY_MAX_BYTES = 300 * 1024 * 1024
local drop_path, drop_tries = nil, 0

local function file_size(path)
    local f = io.open(path, "rb")
    if f == nil then return nil end
    local n = f:seek("end")
    f:close()
    return n
end

local function try_drop_camera_copy()
    if drop_path == nil then return end
    local size = file_size(drop_path)
    if size == nil then
        drop_path = nil
        return
    end
    if size > CAMERA_COPY_MAX_BYTES then
        obs.script_log(obs.LOG_INFO, "Pure gameplay: camera copy is big (resumed on purpose?), kept: " .. drop_path)
        drop_path = nil
        return
    end
    if os.remove(drop_path) then
        obs.script_log(obs.LOG_INFO, "Pure gameplay: deleted the paused camera copy " .. drop_path)
        drop_path = nil
    else
        drop_tries = drop_tries + 1
        if drop_tries > 40 then   -- ~10 s: still locked, leave it
            obs.script_log(obs.LOG_WARNING, "Pure gameplay: could not delete the camera copy " .. drop_path)
            drop_path = nil
        end
    end
end

local function check()
    local streaming = obs.obs_frontend_streaming_active()
    local recording = obs.obs_frontend_recording_active()

    if recording and not was_recording then outro_played = false end

    local scene = current_scene_name()

    if was_recording and not recording then
        local pure = io.open(PURE_FLAG, "rb")
        if pure ~= nil then
            -- pure gameplay: no outro, and the paused camera copy goes away
            pure:close()
            os.remove(PURE_FLAG)
            local path = obs.obs_frontend_get_last_recording()
            if path ~= nil and path ~= "" then
                drop_path, drop_tries = path, 0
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
    try_drop_camera_copy()

    if scene == INTRO_SCENE then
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
    return p
end

function script_defaults(settings)
    obs.obs_data_set_default_bool(settings, "stop_after_outro", true)
    obs.obs_data_set_default_bool(settings, "fix_missed_outro", true)
end

function script_update(settings)
    stop_after_outro = obs.obs_data_get_bool(settings, "stop_after_outro")
    fix_missed_outro = obs.obs_data_get_bool(settings, "fix_missed_outro")
end

function script_load(settings)
    obs.timer_add(check, CHECK_MS)
end

function script_unload()
    obs.timer_remove(check)
end
