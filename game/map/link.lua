-- ==== Persistent link (coop technique #2) ====
-- This Lua has no sockets, so it talks to start_net_link.py through two files:
-- link_out.txt (written here) and link_in.txt (written by the sidecar). Each
-- file holds the whole current picture and ends with END, so a half-written
-- read is skipped. The sidecar keeps one TCP connection to the controller.

-- for the files after this one:
local LINK_IN, LINK_OUT_MS, LINK_IN_MS, LINK_APPLIED_MAX, link, now_ms, gv, sv, run_script, link_write

do
local LINK_OUT = "link_out.txt"
LINK_IN = "link_in.txt"
LINK_OUT_MS = 100
LINK_IN_MS = 50
LINK_APPLIED_MAX = 200
link = {
  CAPTIVE = 5,      -- PRESENCE_CAPTIVE of the server
  out_seq = 0, in_seq = "", last_out = -1000, last_in = -1000, up = false,
  pending = {}, pending_order = {}, next_id = 1, epoch = os.time(),
  applied = {}, applied_order = {}, ea = {}, handlers = {},
  last_clock = -100000, hello = false,
  me = nil,              -- this client's player number, from the server (ME line)
}

function now_ms()
  local ok, t = pcall(getTime)
  if ok and type(t) == "number" then
    return t
  end
  return os.clock() * 1000
end

function gv(name, default)
  local ok, v = pcall(function()
    return game.gvar[name]
  end)
  if ok and v ~= nil then
    return v
  end
  return default
end

local sv_failed = {}
function sv(name, value)
  local ok, err = pcall(function()
    game.gvar[name] = value
  end)
  if not ok and not sv_failed[name] then
    sv_failed[name] = true -- once per name; a silent failure cost an hour on 11.12.2026
    status("gvar write failed: " .. tostring(name) .. " " .. tostring(err))
  end
end

function run_script(name)
  local no = game.script and game.script[name]
  if not no then
    return false
  end
  return pcall(game.call_script, no)
end

-- Queue an event for the server. It is rewritten into link_out.txt until the
-- server's ACK for its id comes back, so a dropped connection does not lose it.
function link_send_event(kind, data)
  local id = "c" .. tostring(link.me or gv("g_rp_local_slot", 0)) .. "-" .. tostring(link.epoch) .. "-" .. tostring(link.next_id)
  link.next_id = link.next_id + 1
  link.pending[id] = tostring(kind) .. "|" .. tostring(data or "")
  link.pending_order[#link.pending_order + 1] = id
  return id
end

-- Register what to do when the server sends an event of this kind.
function link_on(kind, fn)
  link.handlers[kind] = fn
end

function link_is_up()
  return link.up
end

function link_write(t)
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 1, 0)
  local x = lhs("position_get_x", 1) or 0
  local y = lhs("position_get_y", 1) or 0
  local n = lhs("party_get_num_companions", 0) or 0
  local hours = lhs("store_current_hours") or 0
  local view = 0
  local other = gv("g_rp_other_party", -1)
  if other and other > 0 and cf("party_is_active", other) then
    view = 1
    if gv("g_rp_other_hidden", 0) == 1 then
      view = 2
    end
  end
  link.out_seq = link.out_seq + 1
  local lines = {
    tostring(link.out_seq),
    string.format("ST|%d|%d|%d|%d|%d|%d", x, y, n, hours, gv("g_player_is_captive", 0) == 1 and link.CAPTIVE or 0, view),
  }
  local keep = {}
  for i = 1, #link.pending_order do
    local id = link.pending_order[i]
    local body = link.pending[id]
    if body then
      keep[#keep + 1] = id
      lines[#lines + 1] = "EV|" .. id .. "|" .. body
    end
  end
  link.pending_order = keep
  for id in pairs(link.ea) do
    lines[#lines + 1] = "EA|" .. id
  end
  if link.npc_out and link.npc_out ~= "" then
    lines[#lines + 1] = link.npc_out
  end
  if link.nc_out and link.nc_out ~= "" then
    lines[#lines + 1] = link.nc_out
  end
  if link.nl_out and link.nl_out ~= "" then
    lines[#lines + 1] = link.nl_out
  end
  if link.nf_out and link.nf_out ~= "" then
    lines[#lines + 1] = link.nf_out
  end
  if link.nt_out and link.nt_out ~= "" then
    lines[#lines + 1] = link.nt_out
  end
  if link.nq_fresh and link.nq_out then
    -- Big table: written once per rebuild, the sidecar keeps the newest.
    link.nq_fresh = false
    lines[#lines + 1] = link.nq_out
  end
  lines[#lines + 1] = "END"
  local ok, f = pcall(io.open, LINK_OUT, "w")
  if ok and f then
    f:write(table.concat(lines, "\n") .. "\n")
    f:close()
  end
end
end
