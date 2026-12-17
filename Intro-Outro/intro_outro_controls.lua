-- ADVANCE OBS auto intro/outro for OBS (Tools -> Scripts) - PART 2 of 2: the "controls".
-- Load it together with auto_intro_outro.lua.
--   * Start Streaming / Start Recording -> cuts to the "Intro" scene before the output begins,
--     so the first streamed/recorded frame is already the Intro (no game/face flash)
--   * Hotkey "End with Outro" (Settings -> Hotkeys) -> switches to the Outro scene
--
-- Everything here runs on OBS's UI thread (frontend events and frontend hotkeys are delivered
-- there), so switching scenes from here is a direct call and can't freeze OBS. There is no
-- timer in this script on purpose - see the note at the top of auto_intro_outro.lua.

obs = obslua

local INTRO_SCENE, OUTRO_SCENE = "Intro", "Outro"

local intro_on_stream = true
local intro_on_record = true
local hotkey_id = obs.OBS_INVALID_HOTKEY_ID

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

-- A new monitor, or a monitor on another port, gets a new Windows id. A Display Capture still
-- saved with the old id shows NOTHING (2026-12-16: RE9 stream black after the new Samsung took
-- the Gigabyte's port). So every Display Capture is kept on the main monitor (the one at 0,0,
-- where full-screen games run). 2026-12-17: it used to move only a capture whose monitor was gone;
-- God of War went black because the capture sat on the 2nd (still connected) monitor after a
-- screen change. While OBS runs, screen_watch.py does the same every few seconds.
local function fix_display_captures()
    local sources = obs.obs_enum_sources()
    if sources == nil then return end
    for _, src in ipairs(sources) do
        if obs.obs_source_get_unversioned_id(src) == "monitor_capture" then
            local s = obs.obs_source_get_settings(src)
            local cur = obs.obs_data_get_string(s, "monitor_id")
            local props = obs.obs_source_properties(src)
            local p = props ~= nil and obs.obs_properties_get(props, "monitor_id") or nil
            if p ~= nil then
                local found, main, first = false, nil, nil
                for i = 0, obs.obs_property_list_item_count(p) - 1 do
                    local v = obs.obs_property_list_item_string(p, i) or ""
                    local label = obs.obs_property_list_item_name(p, i) or ""
                    if v ~= "" then
                        if v == cur then found = true end
                        if first == nil then first = v end
                        if main == nil and (label:find("Primary", 1, true) or label:find("@ 0,0", 1, true)) then
                            main = v
                        end
                    end
                end
                local pick = main or first
                if pick ~= nil and pick ~= cur and (main ~= nil or not found) then
                    local ns = obs.obs_data_create()
                    obs.obs_data_set_string(ns, "monitor_id", pick)
                    obs.obs_source_update(src, ns)
                    obs.obs_data_release(ns)
                    obs.script_log(obs.LOG_WARNING, "Display Capture '" .. obs.obs_source_get_name(src) ..
                        "': " .. (found and "it was on another monitor" or "its monitor is not connected") ..
                        ", switched to the main monitor")
                end
            end
            if props ~= nil then obs.obs_properties_destroy(props) end
            obs.obs_data_release(s)
        end
    end
    obs.source_list_release(sources)
end

-- the scene transition (e.g. a 300 ms Fade) would show the game/face while fading into the
-- Intro, so the Intro is switched to with a Cut and the user's transition is put back once the
-- output has started (or failed to start)
local restore_transition = nil

local function find_transition(match)
    local list = obs.obs_frontend_get_transitions()
    local found = nil
    if list ~= nil then
        for _, t in ipairs(list) do
            if found == nil and match(t) then found = t end
        end
        if found ~= nil then obs.obs_source_get_ref(found) end
        obs.source_list_release(list)
    end
    return found
end

local function cut_to(name)
    if name == nil or name == current_scene_name() then return end
    local cur = obs.obs_frontend_get_current_transition()
    local cut = find_transition(function(t) return obs.obs_source_get_id(t) == "cut_transition" end)
    if cur ~= nil and cut ~= nil and obs.obs_source_get_id(cur) ~= "cut_transition" then
        restore_transition = obs.obs_source_get_name(cur)
        obs.obs_frontend_set_current_transition(cut)
    end
    if cut ~= nil then obs.obs_source_release(cut) end
    if cur ~= nil then obs.obs_source_release(cur) end
    switch_to(name)
end

local function put_back_transition()
    if restore_transition == nil then return end
    local name = restore_transition
    restore_transition = nil
    local t = find_transition(function(s) return obs.obs_source_get_name(s) == name end)
    if t ~= nil then
        obs.obs_frontend_set_current_transition(t)
        obs.obs_source_release(t)
    end
end

-- EXTRA STREAMS (Kick, ...) - start and stop together with the main (YouTube) stream.
-- The destinations are the outputs saved in the Aitum Multistream dock for the CURRENT profile
-- (%APPDATA%\obs-studio\plugin_config\aitum-multistream\config.json): name, server, key and
-- encoder settings. Aitum itself has no "start with main stream" option, so this script makes its
-- own RTMP output per destination ("cryptic_extra_<name>") on Start Streaming and stops it on Stop
-- Streaming (also when the Outro ends). If the same destination was started by hand in the Aitum
-- dock, that one is left alone and stopped with the main stream too.
-- All of this runs from frontend events = OBS's UI thread, same as Aitum's own buttons.
local extra = {}   -- name -> {output, service, venc, aenc}

local function release_extra(name)
    local e = extra[name]
    if e == nil then return end
    if e.output ~= nil then obs.obs_output_release(e.output) end
    if e.service ~= nil then obs.obs_service_release(e.service) end
    if e.venc ~= nil then obs.obs_encoder_release(e.venc) end
    if e.aenc ~= nil then obs.obs_encoder_release(e.aenc) end
    extra[name] = nil
end

-- saved Aitum outputs: {name, server, key, venc_id, venc_settings (obs_data, caller releases)}
local function aitum_outputs(profile_only)
    local list = {}
    local current = obs.obs_frontend_get_current_profile()
    local path = (os.getenv("APPDATA") or "") .. "/obs-studio/plugin_config/aitum-multistream/config.json"
    local cfg = obs.obs_data_create_from_json_file_safe(path, "bak")
    if cfg == nil then return list end
    local profiles = obs.obs_data_get_array(cfg, "profiles")
    for i = 0, obs.obs_data_array_count(profiles) - 1 do
        local prof = obs.obs_data_array_item(profiles, i)
        if not profile_only or obs.obs_data_get_string(prof, "name") == current then
            local outs = obs.obs_data_get_array(prof, "outputs")
            for j = 0, obs.obs_data_array_count(outs) - 1 do
                local o = obs.obs_data_array_item(outs, j)
                local venc_id = obs.obs_data_get_string(o, "video_encoder")
                if venc_id == "" then venc_id = "obs_nvenc_h264_tex" end
                list[#list + 1] = {
                    name = obs.obs_data_get_string(o, "name"),
                    server = obs.obs_data_get_string(o, "stream_server"),
                    key = obs.obs_data_get_string(o, "stream_key"),
                    venc_id = venc_id,
                    venc_settings = obs.obs_data_get_obj(o, "video_encoder_settings"),
                    -- optional per-platform size / frame rate (Instagram: 1280x720 at 30 fps)
                    scale = obs.obs_data_get_bool(o, "scale"),
                    width = obs.obs_data_get_int(o, "width"),
                    height = obs.obs_data_get_int(o, "height"),
                    fps_div = obs.obs_data_get_int(o, "frame_rate_divisor"),
                }
                obs.obs_data_release(o)
            end
            obs.obs_data_array_release(outs)
        end
        obs.obs_data_release(prof)
    end
    obs.obs_data_array_release(profiles)
    obs.obs_data_release(cfg)
    return list
end

local function output_active(name)
    local out = obs.obs_get_output_by_name(name)
    if out == nil then return false end
    local a = obs.obs_output_active(out)
    obs.obs_output_release(out)
    return a
end

-- per-platform "Go live on" switches (script panel). A platform never switched off counts as on.
local script_settings = nil

local function wants_live(name)
    if script_settings == nil then return true end
    local k = "live_" .. name
    if not obs.obs_data_has_user_value(script_settings, k) then return true end
    return obs.obs_data_get_bool(script_settings, k)
end

-- "Lighter on GPU" switch (script panel), off unless ticked
local function share_main()
    return script_settings ~= nil and obs.obs_data_get_bool(script_settings, "share_main_encoder")
end


-- KICK TITLE SYNC: one point of reference = the title you set in OBS -> Manage Broadcast (YouTube).
-- On Start Streaming (when Kick is ticked) that title + the Kick category below are sent to Kick by
-- Game Mode\Kick-Sync\kick_sync.py through Kick's official API (one-time setup: Setup-Kick-Sync.bat).
-- Runs as a hidden background process, so OBS never waits on the internet.
local KICK_SYNC = script_path() .. "../Kick-Sync/kick_sync.py"

-- pythonw.exe (Python without a console window). The installer writes its full path to
-- settings.json ("python") in the package folder; otherwise the usual install folders are
-- searched, then PATH.
local function file_exists(p)
    local f = io.open(p, "rb")
    if f == nil then return false end
    f:close()
    return true
end

local function find_pythonw()
    local cfg = obs.obs_data_create_from_json_file(script_path() .. "../settings.json")
    if cfg ~= nil then
        local p = obs.obs_data_get_string(cfg, "python")
        obs.obs_data_release(cfg)
        if p ~= nil and p ~= "" and file_exists(p) then return p end
    end
    local la = os.getenv("LOCALAPPDATA") or ""
    local pf = os.getenv("ProgramFiles") or "C:\\Program Files"
    for _, v in ipairs({ "314", "313", "312", "311", "310", "39" }) do
        for _, base in ipairs({ la .. "\\Programs\\Python\\Python" .. v, pf .. "\\Python" .. v }) do
            local p = base .. "\\pythonw.exe"
            if file_exists(p) then return p end
        end
    end
    for _, p in ipairs({ la .. "\\Programs\\Python\\Launcher\\pyw.exe",              -- Python launcher
                         (os.getenv("WINDIR") or "C:\\Windows") .. "\\pyw.exe" }) do
        if file_exists(p) then return p end
    end
    return "pythonw.exe"   -- hope it is on PATH
end
local PYTHONW = find_pythonw()

local ffi = require("ffi")
ffi.cdef[[
typedef struct {
    uint32_t cb; void *lpReserved; void *lpDesktop; void *lpTitle;
    uint32_t dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
    uint16_t wShowWindow, cbReserved2; void *lpReserved2;
    void *hStdInput, *hStdOutput, *hStdError;
} KS_STARTUPINFOW;
typedef struct { void *hProcess, *hThread; uint32_t dwProcessId, dwThreadId; } KS_PROCESS_INFORMATION;
int MultiByteToWideChar(uint32_t cp, uint32_t flags, const char *s, int n, uint16_t *w, int wn);
int CreateProcessW(const uint16_t *app, uint16_t *cmd, void *pa, void *ta, int inherit,
    uint32_t flags, void *env, const uint16_t *dir, KS_STARTUPINFOW *si, KS_PROCESS_INFORMATION *pi);
int CloseHandle(void *h);
uint32_t GetLastError(void);
uint32_t GetCurrentProcessId(void);
]]

local function run_hidden(cmdline)
    local n = ffi.C.MultiByteToWideChar(65001, 0, cmdline, -1, nil, 0)
    local wcmd = ffi.new("uint16_t[?]", n)
    ffi.C.MultiByteToWideChar(65001, 0, cmdline, -1, wcmd, n)
    local si = ffi.new("KS_STARTUPINFOW")
    si.cb = ffi.sizeof(si)
    si.dwFlags = 0x1      -- STARTF_USESHOWWINDOW
    si.wShowWindow = 0    -- SW_HIDE
    local pi = ffi.new("KS_PROCESS_INFORMATION")
    if ffi.C.CreateProcessW(nil, wcmd, nil, nil, 0, 0x08000000, nil, nil, si, pi) == 0 then
        obs.script_log(obs.LOG_WARNING, "Could not start helper " .. PYTHONW .. ", error " .. ffi.C.GetLastError())
        return false
    end
    ffi.C.CloseHandle(pi.hThread)
    ffi.C.CloseHandle(pi.hProcess)
    return true
end

-- CLEAN GAMEPLAY QUESTION (2026-12-08): after Start Streaming a window asks "Record clean gameplay
-- too?" (Intro-Outro\ask_clean_record.py). YES switches the "Clean Recording" filter (Source Record
-- plugin) on the game source (Capture Card or Game Capture) to "record while live"; it stops with
-- the stream.
-- At rest the filter waits in mode 3 = records only while OBS itself records (Start Recording).
-- RECORDING QUESTION (2026-12-08): after Start Recording the same helper (--record) asks "What do
-- you want to record?" CAMERA + MIC = OBS's normal recording (clean file switched off for
-- this recording, mode 0 -> back to 3 below at Stop Recording). PURE GAMEPLAY = OBS's recording is
-- paused and only the clean file runs; at Stop Recording auto_intro_outro.lua deletes the paused
-- camera copy (it sees the flag file the helper writes in %TEMP%).
local ASK_CLEAN = script_path() .. "ask_clean_record.py"
local CLEAN_FILTER = "Clean Recording"
local CLEAN_MODE_AT_REST = 3
local CLEAN_MODE_OFF, CLEAN_MODE_LIVE = 0, 4
local PURE_FLAG = (os.getenv("TEMP") or ".") .. "\\cryptic_pure_gameplay.flag"
local ask_clean_on_stream = true
local ask_on_record = true

-- like run_hidden, but the window of the started program is allowed to show
local function run_window(cmdline)
    local n = ffi.C.MultiByteToWideChar(65001, 0, cmdline, -1, nil, 0)
    local wcmd = ffi.new("uint16_t[?]", n)
    ffi.C.MultiByteToWideChar(65001, 0, cmdline, -1, wcmd, n)
    local si = ffi.new("KS_STARTUPINFOW")
    si.cb = ffi.sizeof(si)
    local pi = ffi.new("KS_PROCESS_INFORMATION")
    if ffi.C.CreateProcessW(nil, wcmd, nil, nil, 0, 0, nil, nil, si, pi) == 0 then
        obs.script_log(obs.LOG_WARNING, "Clean gameplay question: could not start " .. PYTHONW .. ", error " .. ffi.C.GetLastError())
        return false
    end
    ffi.C.CloseHandle(pi.hThread)
    ffi.C.CloseHandle(pi.hProcess)
    return true
end

-- the game source that carries the "Clean Recording" filter: "Capture Card" (PS5 / 2-PC setups)
-- or "Game Capture" (PC games). Found by looking, so every setup runs the same script.
-- Returns a source reference (caller releases it) or nil.
local function clean_source()
    local found = nil
    local list = obs.obs_enum_sources()
    if list ~= nil then
        for _, s in ipairs(list) do
            if found == nil then
                local f = obs.obs_source_get_filter_by_name(s, CLEAN_FILTER)
                if f ~= nil then
                    obs.obs_source_release(f)
                    found = obs.obs_source_get_ref(s)
                end
            end
        end
        obs.source_list_release(list)
    end
    if found == nil then
        -- or a scene: PC Game's "Game Feed" (Game Capture over Display Capture = the game only)
        local scenes = obs.obs_frontend_get_scenes()
        if scenes ~= nil then
            for _, s in ipairs(scenes) do
                if found == nil then
                    local f = obs.obs_source_get_filter_by_name(s, CLEAN_FILTER)
                    if f ~= nil then
                        obs.obs_source_release(f)
                        found = obs.obs_source_get_ref(s)
                    end
                end
            end
            obs.source_list_release(scenes)
        end
    end
    return found
end

local function clean_source_name()
    local src = clean_source()
    if src == nil then return nil end
    local n = obs.obs_source_get_name(src)
    obs.obs_source_release(src)
    return n
end

local function ask_clean(demo, recording)
    local cmd = '"' .. PYTHONW:gsub("/", "\\") .. '" -I "' .. ASK_CLEAN:gsub("/", "\\") .. '"'
    local src = clean_source_name()
    if src ~= nil then cmd = cmd .. ' --source "' .. src:gsub('"', '') .. '"' end
    if recording then cmd = cmd .. " --record" end
    if demo then cmd = cmd .. " --demo" end
    if run_window(cmd) then
        obs.script_log(obs.LOG_INFO, recording and "Asked: camera + mic or pure gameplay?"
            or "Asked: record clean gameplay too?")
    end
end

local function get_clean_mode()
    local mode = nil
    local src = clean_source()
    if src == nil then return nil end
    local f = obs.obs_source_get_filter_by_name(src, CLEAN_FILTER)
    if f ~= nil then
        local s = obs.obs_source_get_settings(f)
        mode = obs.obs_data_get_int(s, "record_mode")
        obs.obs_data_release(s)
        obs.obs_source_release(f)
    end
    obs.obs_source_release(src)
    return mode
end

local function set_clean_mode(mode)
    local src = clean_source()
    if src == nil then return end
    local f = obs.obs_source_get_filter_by_name(src, CLEAN_FILTER)
    if f ~= nil then
        local s = obs.obs_source_get_settings(f)
        if obs.obs_data_get_int(s, "record_mode") ~= mode then
            local upd = obs.obs_data_create()
            obs.obs_data_set_int(upd, "record_mode", mode)
            obs.obs_source_update(f, upd)
            obs.obs_data_release(upd)
        end
        obs.obs_data_release(s)
        obs.obs_source_release(f)
    end
    obs.obs_source_release(src)
end

local function obs_broadcast_title()
    local cfg = obs.obs_frontend_get_profile_config()
    if cfg == nil then return "" end
    return obs.config_get_string(cfg, "YouTube", "Title") or ""
end

-- platform -> its title-sync helper (one point of reference: the Manage Broadcast title)
local TITLE_SYNC = {
    Kick = { script = script_path() .. "../Kick-Sync/kick_sync.py", log = "Kick-Sync\\kick_sync.log" },
    Twitch = { script = script_path() .. "../Twitch-Sync/twitch_sync.py", log = "Twitch-Sync\\twitch_sync.log" },
}

local STREAM_SYNC = script_path() .. "../Stream-Sync/stream_sync.py"
-- "Live Chat" dock (YouTube + Kick chat): a tiny local web server, started hidden when OBS loads this
-- script. It quits by itself when OBS closes; a 2nd copy exits at once (port already taken).
local CHAT_SERVER = script_path() .. "../Live-Chat/chat_server.py"

local function start_chat_server()
    if not file_exists(CHAT_SERVER) then return end
    if run_hidden('"' .. PYTHONW:gsub("/", "\\") .. '" -I "' .. CHAT_SERVER:gsub("/", "\\") .. '"') then
        obs.script_log(obs.LOG_INFO, "Live Chat: chat server started (http://localhost:53691, log Live-Chat\\chat_server.log)")
    end
end

-- OBS's own Stop Streaming / Stop Recording button plays the Outro first: OBS asks "Stop Stream?"
-- (switched on by the installer); this helper answers No and switches to the Outro, and
-- auto_intro_outro.lua stops everything when the Outro ends. It quits when this OBS closes.
local STOP_HELPER = script_path() .. "stop_with_outro.py"

local function start_stop_helper()
    if not file_exists(STOP_HELPER) then return end
    if run_hidden('"' .. PYTHONW:gsub("/", "\\") .. '" -I "' .. STOP_HELPER:gsub("/", "\\") .. '" --obs-pid ' ..
                  tostring(ffi.C.GetCurrentProcessId())) then
        obs.script_log(obs.LOG_INFO, "Stop with Outro: helper started (Stop Streaming / Stop Recording play the Outro first)")
    end
end

-- Keeps every Display Capture on the main monitor while OBS runs (screens or HDR changed mid-stream).
-- It quits when this OBS closes; a 2nd copy for the same OBS exits at once.
local SCREEN_WATCH = script_path() .. "screen_watch.py"

local function start_screen_watch()
    if not file_exists(SCREEN_WATCH) then return end
    if run_hidden('"' .. PYTHONW:gsub("/", "\\") .. '" -I "' .. SCREEN_WATCH:gsub("/", "\\") .. '" --obs-pid ' ..
                  tostring(ffi.C.GetCurrentProcessId())) then
        obs.script_log(obs.LOG_INFO, "Screen watch: started (Display Capture stays on the main monitor)")
    end
end

local function sync_titles()
    local title = obs_broadcast_title()
    if title == "" then
        obs.script_log(obs.LOG_INFO, "Title sync: no title saved in Manage Broadcast, the live YouTube title will be used")
    end
    local category = "Grand Theft Auto VI"
    if script_settings ~= nil then
        local c = obs.obs_data_get_string(script_settings, "kick_category")
        if c ~= nil and c ~= "" then category = c end
    end
    local tf = (os.getenv("TEMP") or ".") .. "\\cryptic_stream_title.txt"
    local f = io.open(tf, "wb")
    if f == nil then return end
    f:write(title)
    f:close()
    local cat = category:gsub('"', "")
    -- one helper for all platforms: as soon as YouTube shows the broadcast (usually 1-2 s after Start
    -- Streaming) it reads its REAL title + #tags and sends title + category + #tags to each one, then
    -- sends again whenever the YouTube title changes while live
    -- (the Manage Broadcast title above is only the fallback if YouTube never shows a broadcast)
    local names = {}
    for name, _ in pairs(TITLE_SYNC) do
        if wants_live(name) then names[#names + 1] = name end
    end
    if #names == 0 then return end
    local cmd = '"' .. PYTHONW:gsub("/", "\\") .. '" -I "' .. STREAM_SYNC:gsub("/", "\\") .. '" sync "' .. tf ..
        '" "' .. cat .. '" ' .. table.concat(names, " ")
    if run_hidden(cmd) then
        obs.script_log(obs.LOG_INFO, "Title sync: copies the YouTube broadcast title + #tags to " ..
            table.concat(names, " + ") .. " (" .. category .. ") - result in Stream-Sync\\stream_sync.log")
    end
end

local shared_enc = {}  -- encoder settings -> {venc, aenc}, only while starting

-- main_venc / main_aenc: YouTube's running encoders ("Lighter on GPU" switch); nil = own encoders
local function start_extra_streams(main_venc, main_aenc)
    shared_enc = {}
    for _, d in ipairs(aitum_outputs(true)) do
        local n = d.name
        if not wants_live(n) then
            obs.script_log(obs.LOG_INFO, "Extra stream '" .. n .. "' is switched off in the script panel, not started")
        elseif n == "" or d.server == "" or d.key == "" then
            obs.script_log(obs.LOG_WARNING, "Extra stream '" .. n .. "' has no server or key in the Aitum dock, skipped")
        elseif output_active("aitum_multi_output_" .. n) or output_active("cryptic_extra_" .. n) then
            obs.script_log(obs.LOG_INFO, "Extra stream '" .. n .. "' is already live, not started again")
        else
            release_extra(n)
            local e = {}
            local ss = obs.obs_data_create()
            obs.obs_data_set_string(ss, "server", d.server)
            obs.obs_data_set_string(ss, "key", d.key)
            e.service = obs.obs_service_create("rtmp_custom", "cryptic_extra_service_" .. n, ss, nil)
            obs.obs_data_release(ss)
            -- platforms with identical encoder settings (Kick + Twitch at 6000 kbps) share ONE
            -- encode: the laptop GPU has a single NVENC chip, also busy with YouTube + clean recording
            local scaled = d.scale and d.width > 0 and d.height > 0
            -- 2026-12-17: the PC Game canvas follows the monitor (2560x1440 / 4K) so RECORDINGS keep the
            -- game's full resolution; streams stay 1080p (YouTube = OBS's Rescale Output 1920x1080), so an
            -- unscaled extra stream gets the same 1080p here
            if not scaled then
                local ovi = obs.obs_video_info()
                if obs.obs_get_video_info(ovi) and ovi.output_height > 1080 then
                    d.height = 1080
                    d.width = math.floor(ovi.output_width * 1080 / ovi.output_height / 2 + 0.5) * 2
                    scaled = true
                end
            end
            local ekey = d.venc_id .. "|" .. (d.venc_settings ~= nil and obs.obs_data_get_json(d.venc_settings) or "") ..
                "|" .. (scaled and (d.width .. "x" .. d.height) or "full") .. "|" .. tostring(d.fps_div)
            local sh = shared_enc[ekey]
            if main_venc ~= nil and main_aenc ~= nil then
                -- "Lighter on GPU": reuse YouTube's running encode, no extra NVENC session
                sh = { venc = main_venc, aenc = main_aenc }
                obs.script_log(obs.LOG_INFO, "Extra stream '" .. n .. "' reuses the YouTube encoder (lighter on GPU)")
            elseif sh == nil then
                sh = {}
                sh.venc = obs.obs_video_encoder_create(d.venc_id, "cryptic_extra_video_" .. n, d.venc_settings, nil)
                obs.obs_encoder_set_video(sh.venc, obs.obs_get_video())
                if scaled then
                    obs.obs_encoder_set_scaled_size(sh.venc, d.width, d.height)
                    obs.obs_encoder_set_gpu_scale_type(sh.venc, obs.OBS_SCALE_LANCZOS)
                end
                if d.fps_div > 1 then obs.obs_encoder_set_frame_rate_divisor(sh.venc, d.fps_div) end
                local as = obs.obs_data_create()
                obs.obs_data_set_int(as, "bitrate", 160)
                sh.aenc = obs.obs_audio_encoder_create("ffmpeg_aac", "cryptic_extra_audio_" .. n, as, 0, nil)
                obs.obs_data_release(as)
                obs.obs_encoder_set_audio(sh.aenc, obs.obs_get_audio())
                shared_enc[ekey] = sh
            else
                obs.script_log(obs.LOG_INFO, "Extra stream '" .. n .. "' shares the encoder of an earlier platform")
            end
            e.venc = obs.obs_encoder_get_ref(sh.venc)
            e.aenc = obs.obs_encoder_get_ref(sh.aenc)
            e.output = obs.obs_output_create("rtmp_output", "cryptic_extra_" .. n, nil, nil)
            obs.obs_output_set_video_encoder(e.output, e.venc)
            obs.obs_output_set_audio_encoder(e.output, e.aenc, 0)
            obs.obs_output_set_service(e.output, e.service)
            obs.obs_output_set_reconnect_settings(e.output, 25, 2)
            extra[n] = e
            if obs.obs_output_start(e.output) then
                obs.script_log(obs.LOG_INFO, "Main stream starting, started extra stream '" .. n .. "'")
            else
                obs.script_log(obs.LOG_WARNING, "Extra stream '" .. n .. "' failed to start: " ..
                    tostring(obs.obs_output_get_last_error(e.output)))
            end
        end
        if d.venc_settings ~= nil then obs.obs_data_release(d.venc_settings) end
    end
    for _, sh in pairs(shared_enc) do
        obs.obs_encoder_release(sh.venc)
        obs.obs_encoder_release(sh.aenc)
    end
    shared_enc = {}
end

local function stop_extra_streams()
    for n, e in pairs(extra) do
        if e.output ~= nil and obs.obs_output_active(e.output) then
            obs.script_log(obs.LOG_INFO, "Main stream stopped, stopping extra stream '" .. n .. "'")
            obs.obs_output_stop(e.output)
        end
    end
    -- ones started by hand in the Aitum dock
    local names = { Kick = true }
    for _, d in ipairs(aitum_outputs(false)) do
        names[d.name] = true
        if d.venc_settings ~= nil then obs.obs_data_release(d.venc_settings) end
    end
    for n, _ in pairs(names) do
        local out = obs.obs_get_output_by_name("aitum_multi_output_" .. n)
        if out ~= nil then
            if obs.obs_output_active(out) then
                obs.script_log(obs.LOG_INFO, "Main stream stopped, stopping Aitum stream '" .. n .. "' too")
                obs.obs_output_stop(out)
            end
            obs.obs_output_release(out)
        end
    end
end

local function on_event(event)
    -- monitor changed since the last time? (at OBS start, setup switch, Start Streaming/Recording)
    if event == obs.OBS_FRONTEND_EVENT_FINISHED_LOADING
        or event == obs.OBS_FRONTEND_EVENT_SCENE_COLLECTION_CHANGED
        or event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTING
        or event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTING then
        fix_display_captures()
    end
    if event == obs.OBS_FRONTEND_EVENT_STREAMING_STOPPING
        or event == obs.OBS_FRONTEND_EVENT_STREAMING_STOPPED then
        stop_extra_streams()
    end
    -- clean gameplay: wait for the answer before recording; back to rest when the stream ends
    -- (while OBS is also recording, that recording's choice is left alone)
    if (event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTING
        or event == obs.OBS_FRONTEND_EVENT_STREAMING_STOPPED)
        and not obs.obs_frontend_recording_active() then
        set_clean_mode(CLEAN_MODE_AT_REST)
    end
    if event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTED and ask_clean_on_stream then
        ask_clean(false)
    end
    -- recording question: camera + mic or pure gameplay
    if event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTING then
        os.remove(PURE_FLAG)   -- a flag left over from a crash must not delete this recording
    end
    if event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTED and ask_on_record then
        ask_clean(false, true)
    end
    if event == obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED then
        local m = get_clean_mode()
        if m == CLEAN_MODE_OFF or (m == CLEAN_MODE_LIVE and not obs.obs_frontend_streaming_active()) then
            set_clean_mode(CLEAN_MODE_AT_REST)
        end
    end
    if event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTING then
        if intro_on_stream then cut_to(INTRO_SCENE) end
        sync_titles()
        if not share_main() then start_extra_streams() end
    elseif event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTING then
        if intro_on_record and not obs.obs_frontend_streaming_active() then cut_to(INTRO_SCENE) end
    elseif event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTED
        or event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTED
        or event == obs.OBS_FRONTEND_EVENT_STREAMING_STOPPED
        or event == obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED then
        put_back_transition()
    end
    -- "Lighter on GPU": start the extra platforms only once YouTube is live, on its encoder
    if event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTED and share_main() then
        local out = obs.obs_frontend_get_streaming_output()
        local v, a = nil, nil
        if out ~= nil then
            v = obs.obs_output_get_video_encoder(out)
            a = obs.obs_output_get_audio_encoder(out, 0)
        end
        if v == nil or a == nil then
            obs.script_log(obs.LOG_WARNING, "YouTube encoder not found, extra streams use their own encoder")
            v, a = nil, nil
        end
        start_extra_streams(v, a)
        if out ~= nil then obs.obs_output_release(out) end
    end
end

local function end_with_outro(pressed)
    if pressed then switch_to(OUTRO_SCENE) end
end

function script_description()
    return "<b>Advance OBS - part 2: controls</b><br>" ..
        "Start Streaming / Start Recording cuts to the Intro. <b>Stop Streaming / Stop Recording</b> " ..
        "play the Outro first, then stop by themselves (also <i>End with Outro</i>, Ctrl+Alt+O, or " ..
        "click the Outro scene).<br>" ..
        "Start/Stop Streaming also starts/stops the platforms ticked under <i>Go live on</i> " ..
        "(they come from the Aitum Multistream dock; no key = greyed out).<br>" ..
        "<b>Also load <i>auto_intro_outro.lua</i></b> (it moves on after the videos end)."
end

function script_properties()
    local p = obs.obs_properties_create()

    -- "Go live on": YouTube is the main stream (the Start Streaming button), always on;
    -- every platform saved in the Aitum dock for this profile gets its own switch.
    local live = obs.obs_properties_create()
    local yt = obs.obs_properties_add_bool(live, "live_main", "YouTube  (main stream - the Start Streaming button)")
    obs.obs_property_set_enabled(yt, false)
    local dests = aitum_outputs(true)
    for _, d in ipairs(dests) do
        if d.name ~= "" then
            local label = d.name
            local nokey = d.server == "" or d.key == ""
            if nokey then label = d.name .. "  (no key - add it in the Aitum Multistream dock)" end
            local cb = obs.obs_properties_add_bool(live, "live_" .. d.name, label)
            if nokey then obs.obs_property_set_enabled(cb, false) end
        end
        if d.venc_settings ~= nil then obs.obs_data_release(d.venc_settings) end
    end
    if #dests == 0 then
        obs.obs_properties_add_text(live, "live_none",
            "No extra platforms for this profile. Add one in the Aitum Multistream dock (gear), then click Refresh.",
            obs.OBS_TEXT_INFO)
    end
    obs.obs_properties_add_bool(live, "share_main_encoder",
        "Lighter on GPU: Kick/Twitch reuse the YouTube encoder (same bitrate as YouTube, keep it at 8000 kbps or less)")
    obs.obs_properties_add_text(live, "kick_category", "Game / category (Kick + Twitch)", obs.OBS_TEXT_DEFAULT)
    obs.obs_properties_add_text(live, "kick_title_info",
        "Kick and Twitch get the same title + #hashtags as your YouTube broadcast, at Start Streaming (and again if you change the YouTube title while live). Kick has no thumbnail setting: it uses your live video. Log: Stream-Sync\\stream_sync.log",
        obs.OBS_TEXT_INFO)
    obs.obs_properties_add_button(live, "live_refresh", "Refresh platform list", function(props, prop)
        return true
    end)
    obs.obs_properties_add_group(p, "go_live_on", "Go live on", obs.OBS_GROUP_NORMAL, live)

    obs.obs_properties_add_bool(p, "intro_on_stream", "Play Intro when stream starts")
    obs.obs_properties_add_bool(p, "intro_on_record", "Play Intro when recording starts")
    obs.obs_properties_add_bool(p, "ask_clean_on_stream",
        "Ask \"Stream + pure gameplay, or only stream?\" when I start streaming (no answer in 30 s = pure gameplay too)")
    obs.obs_properties_add_button(p, "ask_clean_preview", "Show that question now (test, changes nothing)",
        function(props, prop)
            ask_clean(true)
            return false
        end)
    obs.obs_properties_add_bool(p, "ask_on_record",
        "Ask \"Camera + mic or pure gameplay?\" when I start recording (no answer in 20 s = pure gameplay)")
    obs.obs_properties_add_button(p, "ask_record_preview", "Show the recording question now (test, changes nothing)",
        function(props, prop)
            ask_clean(true, true)
            return false
        end)
    return p
end

function script_defaults(settings)
    obs.obs_data_set_default_bool(settings, "intro_on_stream", true)
    obs.obs_data_set_default_bool(settings, "intro_on_record", true)
    obs.obs_data_set_default_bool(settings, "ask_clean_on_stream", true)
    obs.obs_data_set_default_bool(settings, "ask_on_record", true)
    obs.obs_data_set_default_bool(settings, "live_main", true)
    obs.obs_data_set_default_string(settings, "kick_category", "Grand Theft Auto VI")
    for _, d in ipairs(aitum_outputs(false)) do
        if d.name ~= "" then
            -- ticked by default only when it has a key
            obs.obs_data_set_default_bool(settings, "live_" .. d.name, d.server ~= "" and d.key ~= "")
        end
        if d.venc_settings ~= nil then obs.obs_data_release(d.venc_settings) end
    end
end

function script_update(settings)
    script_settings = settings
    intro_on_stream = obs.obs_data_get_bool(settings, "intro_on_stream")
    intro_on_record = obs.obs_data_get_bool(settings, "intro_on_record")
    ask_clean_on_stream = obs.obs_data_get_bool(settings, "ask_clean_on_stream")
    ask_on_record = obs.obs_data_get_bool(settings, "ask_on_record")
end

function script_load(settings)
    script_settings = settings
    hotkey_id = obs.obs_hotkey_register_frontend("cryptic_end_with_outro", "End with Outro", end_with_outro)
    local saved = obs.obs_data_get_array(settings, "end_with_outro_hotkey")
    obs.obs_hotkey_load(hotkey_id, saved)
    obs.obs_data_array_release(saved)
    obs.obs_frontend_add_event_callback(on_event)
    fix_display_captures()   -- a script reload mid-session (at OBS start the sources load later)
    start_chat_server()
    start_stop_helper()
    start_screen_watch()
end

function script_unload()
    obs.obs_frontend_remove_event_callback(on_event)
    for n, e in pairs(extra) do
        if e.output ~= nil and obs.obs_output_active(e.output) then obs.obs_output_force_stop(e.output) end
        release_extra(n)
    end
end

function script_save(settings)
    local saved = obs.obs_hotkey_save(hotkey_id)
    obs.obs_data_set_array(settings, "end_with_outro_hotkey", saved)
    obs.obs_data_array_release(saved)
end
