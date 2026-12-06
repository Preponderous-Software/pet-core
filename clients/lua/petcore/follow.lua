-- The follow controller (SPEC section 6).

local model = require("petcore.model")

local M = {}

local Vec3, ZERO = model.Vec3, model.ZERO
local distance, flat_distance, effective_mode = model.distance, model.flat_distance, model.effective_mode
local cos, sin, pi, max, min = math.cos, math.sin, math.pi, math.max, math.min

local RULE_DEFAULTS = {
  teleport_distance = 45.0, broken_path_seconds = 3.0, catch_up_distance = 12.0,
  rejoin_distance = 15.0, start_slack = 1.2, stop_slack = 0.2, sit_after = 2.5, lie_after = 14.0,
  still_speed = 0.3, run_gap = 6.0, owner_run_speed = 3.2, walk_speed = 1.8, run_speed = 5.5,
  max_speed = 9.0, run_speed_factor = 1.15, min_follow_distance = 0.5,
  broken_path_follow_factor = 2.5, wander_speed = 1.1, wander_radius = 5.0, roam_radius = 12.0,
  home_teleport_distance = 30.0, stay_return_distance = 1.5, stay_teleport_distance = 40.0,
  stay_run_distance = 5.0, stay_lie_after = 20.0, arrived = 0.8, idle_min = 4.0, idle_spread = 8.0,
  nap_chance_day = 0.3, nap_chance_night = 0.7, nap_min = 30.0, nap_spread = 40.0,
}

M.FollowRules = {}
function M.FollowRules.new(overrides)
  return model.with_defaults("FollowRules", RULE_DEFAULTS, overrides)
end

local INPUT_DEFAULTS = {
  mode = "follow", pet = ZERO, owner = ZERO, owner_forward = ZERO, owner_speed = 0.0,
  owner_in_vehicle = false, has_home = false, home = ZERO, has_stay = false, stay = ZERO,
  follow_distance = 0.0, home_when_away = false, path_broken = false, night = false,
}

-- FollowInput.new{ owner = Vec3.new(5, 0, 0), owner_speed = 1.5, follow_distance = 2 }: what the
-- game knows this frame. Positions are Vec3 (Y up); every field has a default.
M.FollowInput = {}
function M.FollowInput.new(fields)
  return model.with_defaults("FollowInput", INPUT_DEFAULTS, fields)
end

local function back(i)
  local fwd = i.owner_forward:flat_normalized()
  if fwd:flat_length() < 0.5 then
    return Vec3.new(0.0, 0.0, -1.0)
  end
  return fwd:scale(-1.0)
end

-- Where a teleporting pet appears: behind the owner, out of view (SPEC 6.1).
function M.behind_of(i, r)
  r = r or M.FollowRules.new()
  return i.owner + back(i):scale(max(r.min_follow_distance, i.follow_distance) + 0.5)
end
local behind_of = M.behind_of

-- A decision: act ("hold", "move", "teleport"), pose ("stand", "sit", "lie", "walk", "run"),
-- target (Vec3), speed (m/s) and reason (SPEC 6.6, for logs only).
local function decision(act, pose, target, speed, reason)
  return { act = act, pose = pose, target = target, speed = speed, reason = reason }
end

local FollowController = {}
FollowController.__index = FollowController
M.FollowController = FollowController

function FollowController.new(seed, rules)
  return setmetatable({
    rules = rules or M.FollowRules.new(),
    rng = model.PetRandom.new(seed),
    clock = 0.0,
    owner_still = 0.0,
    path_broken_for = 0.0,
    moving = false,
    owner_was_driving = false,
    away_at_home = false,
    has_wander = false,
    wander_target = ZERO,
    idle_until = 0.0,
    nap_until = 0.0,
    held_for = 0.0,
    roam_anchor = nil,
  }, FollowController)
end

-- "Follow me": clears away-at-home and was-driving, drops the wander target, ends any nap.
function FollowController:recall()
  self.away_at_home = false
  self.owner_was_driving = false
  self.has_wander = false
  self.nap_until = 0.0
end

local function hold(pose, at, why)
  return decision("hold", pose, at, 0.0, why)
end

function FollowController:teleport(to, why)
  self.moving = false
  self.path_broken_for = 0.0
  return decision("teleport", "stand", to, 0.0, why)
end

-- One frame: `i` is a FollowInput, `dt` the seconds since the last tick. Returns a decision.
function FollowController:tick(i, dt)
  local r = self.rules
  if dt ~= dt or dt < 0 then
    dt = 0.0
  end
  self.clock = self.clock + dt
  self.owner_still = i.owner_speed < r.still_speed and self.owner_still + dt or 0.0
  self.path_broken_for = i.path_broken and self.path_broken_for + dt or 0.0

  local mode = effective_mode(i.mode, i.has_home)
  if mode ~= "wander" then
    self.roam_anchor = nil
  end
  if mode ~= "follow" then
    self.away_at_home = false
    self.owner_was_driving = false
    if mode == "home" then
      return self:at_home(i)
    end
    if mode == "wander" then
      return self:roaming(i)
    end
    return self:staying(i, dt)
  end

  if i.owner_in_vehicle then
    self.owner_was_driving = true
    self.moving = false
    if i.home_when_away and i.has_home then
      self.away_at_home = true
    else
      return hold("sit", i.pet, "owner_in_vehicle")
    end
  elseif self.owner_was_driving then
    self.owner_was_driving = false
    if not self.away_at_home and flat_distance(i.pet, i.owner) > r.catch_up_distance then
      return self:teleport(behind_of(i, r), "owner_left_vehicle")
    end
  end

  if self.away_at_home then
    if not i.owner_in_vehicle and flat_distance(i.owner, i.pet) < r.rejoin_distance then
      self.away_at_home = false
    else
      return self:at_home(i)
    end
  end
  return self:following(i)
end

function FollowController:following(i)
  local r = self.rules
  local follow = max(r.min_follow_distance, i.follow_distance)
  local flat = flat_distance(i.pet, i.owner)
  local full = distance(i.pet, i.owner)
  if full > r.teleport_distance then
    return self:teleport(behind_of(i, r), "too_far")
  end
  if self.path_broken_for > r.broken_path_seconds and flat > follow * r.broken_path_follow_factor then
    return self:teleport(behind_of(i, r), "no_path")
  end
  if not self.moving and flat > follow + r.start_slack then
    self.moving = true
  end
  if self.moving and flat <= follow + r.stop_slack then
    self.moving = false
  end
  if self.moving then
    local run = flat > follow + r.run_gap or i.owner_speed > r.owner_run_speed
    local speed
    if run then
      speed = min(r.max_speed, max(r.run_speed, i.owner_speed * r.run_speed_factor))
    else
      speed = max(r.walk_speed, min(i.owner_speed, r.owner_run_speed))
    end
    local side = (i.pet - i.owner):flat_normalized()
    if side:flat_length() < 0.5 then
      side = back(i)
    end
    return decision("move", run and "run" or "walk", i.owner + side:scale(follow), speed,
      run and "catching_up" or "following")
  end
  local pose = "stand"
  if self.owner_still > r.lie_after then
    pose = "lie"
  elseif self.owner_still > r.sit_after then
    pose = "sit"
  end
  return hold(pose, i.pet, "by_owner")
end

function FollowController:staying(i, dt)
  local r = self.rules
  local spot = i.has_stay and i.stay or i.pet
  local d = flat_distance(i.pet, spot)
  if d > r.stay_teleport_distance
      or (self.path_broken_for > r.broken_path_seconds and d > r.stay_return_distance * 2) then
    self.held_for = 0.0
    return self:teleport(spot, "stay_teleport")
  end
  if d > r.stay_return_distance then
    self.held_for = 0.0
    local run = d > r.stay_run_distance
    return decision("move", run and "run" or "walk", spot, run and r.run_speed or r.walk_speed,
      run and "stay_run" or "stay_walk")
  end
  self.held_for = self.held_for + dt
  return hold(self.held_for > r.stay_lie_after and "lie" or "sit", i.pet, "staying")
end

function FollowController:at_home(i)
  local r = self.rules
  local from_home = flat_distance(i.pet, i.home)
  if from_home > r.home_teleport_distance
      or (self.path_broken_for > r.broken_path_seconds and from_home > r.wander_radius * 2) then
    self.has_wander = false
    self.nap_until = 0.0
    return self:teleport(i.home, "home_teleport")
  end
  return self:potter(i, i.home, r.wander_radius)
end

function FollowController:roaming(i)
  if self.roam_anchor == nil then
    self.roam_anchor = i.pet
    self.has_wander = false
  end
  return self:potter(i, self.roam_anchor, self.rules.roam_radius)
end

function FollowController:potter(i, centre, radius)
  local r, rng = self.rules, self.rng
  if self.clock < self.nap_until then
    return hold("lie", i.pet, "napping")
  end
  if self.has_wander then
    if flat_distance(i.pet, self.wander_target) > r.arrived and self.path_broken_for < r.broken_path_seconds then
      return decision("move", "walk", self.wander_target, r.wander_speed, "wandering")
    end
    self.has_wander = false
    self.idle_until = self.clock + r.idle_min + rng:next_double() * r.idle_spread
    if rng:next_double() < (i.night and r.nap_chance_night or r.nap_chance_day) then
      self.nap_until = self.clock + r.nap_min + rng:next_double() * r.nap_spread
    end
  end
  if self.clock < self.idle_until then
    return hold("sit", i.pet, "resting")
  end
  local a = rng:next_double() * pi * 2.0
  local rr = 1.0 + rng:next_double() * (radius - 1.0)
  self.wander_target = centre + Vec3.new(cos(a) * rr, 0.0, sin(a) * rr)
  self.has_wander = true
  return decision("move", "walk", self.wander_target, r.wander_speed, "wandering")
end

return M
