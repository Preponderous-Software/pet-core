-- Direct commands: tap/hold on a pet, send to a spot, which pet is looked at (SPEC section 7).
--
-- Indices are 1-based, as everywhere in Lua: spread(spot, 1, n) is the spec's index 0, and
-- looked_at returns the 1-based index of the point, or nil where the spec says -1.

local model = require("petcore.model")

local M = {}

local Vec3, distance, flat_distance = model.Vec3, model.distance, model.flat_distance

-- ------------------------------------------------------------------ tap or hold (SPEC 7.1)

local PRESS_DEFAULTS = { hold_seconds = 0.5, fill_delay = 0.12, look_away_seconds = 0.25 }

M.PressRules = {}
function M.PressRules.new(overrides)
  return model.with_defaults("PressRules", PRESS_DEFAULTS, overrides)
end

local HoldPress = {}
HoldPress.__index = HoldPress
M.HoldPress = HoldPress

-- `press.id` is the pet being pressed, or nil when no press is active.
function HoldPress.new(rules)
  return setmetatable({ rules = rules or M.PressRules.new(), id = nil, since = 0.0, last = 0.0,
    away = 0.0, used = false }, HoldPress)
end

function HoldPress:active()
  return self.id ~= nil
end

function HoldPress:start(pet_id, now)
  self.id = pet_id
  self.since = now
  self.last = now
  self.away = 0.0
  self.used = false
end

function HoldPress:cancel()
  self.id = nil
end

-- Returns "none", "pending", "tap" or "hold".
function HoldPress:tick(now, key_down, on_pet)
  if self.id == nil then
    return "none"
  end
  local r = self.rules
  local dt = math.max(0.0, now - self.last)
  self.last = now
  if self.used then
    if not key_down then
      self.id = nil
    end
    return "none"
  end
  self.away = on_pet and 0.0 or self.away + dt
  if self.away > r.look_away_seconds then
    self.used = true
    if not key_down then
      self.id = nil
    end
    return "none"
  end
  local held = now - self.since
  if not key_down then
    self.id = nil
    return held < r.hold_seconds and "tap" or "none"
  end
  if held >= r.hold_seconds then
    self.used = true
    return "hold"
  end
  return "pending"
end

-- 0..1 for a radial ring.
function HoldPress:fill(now)
  if self.id == nil or self.used then
    return 0.0
  end
  local r = self.rules
  local t = (now - self.since - r.fill_delay) / (r.hold_seconds - r.fill_delay)
  if t <= 0 then
    return 0.0
  end
  if t >= 1 then
    return 1.0
  end
  return t
end

-- ------------------------------------------------------------------ send (SPEC 7.2)

local SEND_DEFAULTS = {
  range = 30.0, ground_normal_y = 0.6, nav_slack = 1.2, nav_slack_y = 1.5, look_radius = 0.6,
  look_widen = 0.01, look_tie = 0.15, spread_radius = 0.9,
}

M.SendRules = {}
function M.SendRules.new(overrides)
  return model.with_defaults("SendRules", SEND_DEFAULTS, overrides)
end

-- Returns result, target: result is "ok", "no_spot", "too_far", "not_ground" or "no_path";
-- target is the walkable point on ok, else the hit point.
function M.validate_send(eye, hit, hit_point, normal_y, sampled, nav_point, r)
  r = r or M.SendRules.new()
  if not hit or hit_point.x ~= hit_point.x or hit_point.y ~= hit_point.y or hit_point.z ~= hit_point.z then
    return "no_spot", hit_point
  end
  if distance(eye, hit_point) > r.range then
    return "too_far", hit_point
  end
  if not (normal_y >= r.ground_normal_y) then
    return "not_ground", hit_point
  end
  if not sampled or flat_distance(hit_point, nav_point) > r.nav_slack
      or math.abs(hit_point.y - nav_point.y) > r.nav_slack_y then
    return "no_path", hit_point
  end
  return "ok", nav_point
end

-- candidates: list of { id = ..., mode = ..., distance = ... }. Returns the ids of following
-- pets, nearest first (stable): all of them when send_all, else at most one.
function M.pick_send(candidates, send_all)
  local following = {}
  for k, c in ipairs(candidates) do
    if c.mode == "follow" and c.id ~= nil and c.id ~= "" and c.distance == c.distance then
      following[#following + 1] = { c = c, k = k }
    end
  end
  table.sort(following, function(a, b)
    if a.c.distance ~= b.c.distance then
      return a.c.distance < b.c.distance
    end
    return a.k < b.k
  end)
  local ids = {}
  for n, f in ipairs(following) do
    if not send_all and n > 1 then
      break
    end
    ids[n] = f.c.id
  end
  return ids
end

-- Spreads `count` pets round a spot; `index` is 1-based (index < 1 or count <= 1: the spot).
function M.spread(spot, index, count, r)
  r = r or M.SendRules.new()
  if count <= 1 or index < 1 then
    return spot
  end
  local a = math.pi * 2.0 * (index - 1) / count
  return spot + Vec3.new(math.cos(a) * r.spread_radius, 0.0, math.sin(a) * r.spread_radius)
end

-- The 1-based index of the point the player looks at, or nil.
function M.looked_at(eye, forward, points, r)
  r = r or M.SendRules.new()
  local fl = forward:length()
  if fl < 1e-5 then
    return nil
  end
  local f = forward:scale(1.0 / fl)
  local best, best_off, best_along = nil, math.huge, math.huge
  for k, pt in ipairs(points) do
    local to = pt - eye
    local along = to.x * f.x + to.y * f.y + to.z * f.z
    if not (along <= 0 or along > r.range) then
      local off = (to - f:scale(along)):length()
      if not (off > r.look_radius + along * r.look_widen)
          and (off < best_off - r.look_tie or (math.abs(off - best_off) <= r.look_tie and along < best_along)) then
        best, best_off, best_along = k, off, along
      end
    end
  end
  return best
end

return M
