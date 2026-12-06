-- Mood, taming and befriending, access and orders (SPEC sections 3.3, 4, 5, 9).

local model = require("petcore.model")

local M = {}

local DEFAULT_MOOD, UNLIMITED_TREATS = model.DEFAULT_MOOD, model.UNLIMITED_TREATS
local safe_id = model.safe_id

-- ------------------------------------------------------------------ mood (SPEC 4)

function M.clamp_mood(h, r)
  r = r or DEFAULT_MOOD
  if h ~= h then
    return r.start
  end
  if h < 0 then
    return 0.0
  end
  if h > r.max then
    return r.max
  end
  return h
end
local clamp_mood = M.clamp_mood

function M.hungry(p, today)
  return p.fed_day ~= today
end

function M.sad(happiness, r)
  return happiness < (r or DEFAULT_MOOD).sad_below
end

-- Advances every pet's mood to `today`; returns the number of days that ended.
function M.advance_to(state, today, r)
  r = r or DEFAULT_MOOD
  if today < 0 then
    return 0
  end
  if state.last_day < 0 or state.last_day > today then
    state.last_day = today
    return 0
  end
  local days = math.min(today - state.last_day, r.max_catch_up_days)
  for d = 0, days - 1 do
    local ended = today - days + d
    for _, p in ipairs(state.pets) do
      if p.fed_day ~= ended and p.adopted_day <= ended then
        p.happiness = clamp_mood(p.happiness - r.hungry_day_loss, r)
      end
    end
  end
  state.last_day = today
  return days
end

-- A pat; returns the happiness actually gained (0 once over the daily limit).
function M.pat(p, today, r)
  r = r or DEFAULT_MOOD
  if p.pet_day ~= today then
    p.pet_day = today
    p.pets_today = 0
  end
  p.pets_today = p.pets_today + 1
  if p.pets_today > r.max_pets_per_day then
    return 0.0
  end
  local before = p.happiness
  p.happiness = clamp_mood(p.happiness + r.pet_gain, r)
  return p.happiness - before
end

-- A treat from the state's bag; returns "fed", "full" or "no_treats".
function M.feed(state, p, today, r)
  r = r or DEFAULT_MOOD
  if p.treats_day ~= today then
    p.treats_day = today
    p.treats_today = 0
  end
  if p.treats_today >= r.max_treats_per_day then
    return "full"
  end
  if state.treats ~= UNLIMITED_TREATS then
    if state.treats <= 0 then
      return "no_treats"
    end
    state.treats = state.treats - 1
  end
  p.treats_today = p.treats_today + 1
  local meal = p.fed_day ~= today
  p.fed_day = today
  p.happiness = clamp_mood(p.happiness + (meal and r.meal_gain or r.snack_gain), r)
  return "fed"
end

function M.wants_treat(p, today, r)
  r = r or DEFAULT_MOOD
  return p.treats_day ~= today or p.treats_today < r.max_treats_per_day
end

-- ------------------------------------------------------------------ taming (SPEC 5.1)

function M.odds_succeeds(chance, roll)
  return chance == chance and roll == roll and roll < chance
end
local odds_succeeds = M.odds_succeeds

-- Returns "ok", "not_tameable", "already_pet", "disabled", "at_limit" or "missing_items".
function M.tame_check(tameable, already_pet, enabled, pet_count, pet_limit, items_held, items_required)
  if not tameable then
    return "not_tameable"
  end
  if already_pet then
    return "already_pet"
  end
  if not enabled then
    return "disabled"
  end
  if pet_count >= pet_limit then
    return "at_limit"
  end
  if items_held < items_required then
    return "missing_items"
  end
  return "ok"
end

function M.tame_ends_session(check)
  return check ~= "ok" and check ~= "disabled"
end

-- Returns { tamed, items_consumed, end_session }.
function M.tame_attempt(chance, roll, cancel_after_fail)
  local ok = odds_succeeds(chance, roll)
  return { tamed = ok, items_consumed = true, end_session = ok or (cancel_after_fail and true or false) }
end

-- ------------------------------------------------------------------ befriending (SPEC 5.2)

local BOND_DEFAULTS = {
  feeds_needed = 3, min_gap_seconds = 6.0, forget_seconds = 600.0, chance_per_feed = 1.0,
  far_keep = 4.0, near_keep = 1.5,
}

M.BondRules = {}
function M.BondRules.new(overrides)
  return model.with_defaults("BondRules", BOND_DEFAULTS, overrides)
end

local Bond = {}
Bond.__index = Bond
M.Bond = Bond

function Bond.new(rules)
  return setmetatable({ rules = rules or M.BondRules.new(), started = false, last = 0.0, feeds = 0 }, Bond)
end

-- A treat offered at time `now` (seconds) with a roll in [0, 1); returns "ate", "too_soon",
-- "refused" or "befriended".
function Bond:feed(now, roll)
  local r = self.rules
  roll = roll or 0.0
  if self.started and now - self.last > r.forget_seconds then
    self.feeds = 0
    self.started = false
  end
  if self.started and now - self.last < r.min_gap_seconds then
    return "too_soon"
  end
  self.started = true
  self.last = now
  if not odds_succeeds(r.chance_per_feed, roll) then
    return "refused"
  end
  self.feeds = self.feeds + 1
  return self.feeds >= r.feeds_needed and "befriended" or "ate"
end

function Bond:remembers(now)
  return self.feeds > 0 and now - self.last <= self.rules.forget_seconds
end

function Bond:trust(now)
  if not self:remembers(now) then
    return 0.0
  end
  return math.min(1.0, self.feeds / math.max(1, self.rules.feeds_needed))
end

function Bond:keep_away(now)
  local r = self.rules
  return r.far_keep - (r.far_keep - r.near_keep) * self:trust(now)
end

-- ------------------------------------------------------------------ access (SPEC 7.3, 9)

local GROUPS = {}
for _, c in ipairs({ "view", "pat", "feed", "mount" }) do
  GROUPS[c] = "interact"
end
for _, c in ipairs({ "follow", "stay", "wander", "home", "call", "gather", "send", "recall" }) do
  GROUPS[c] = "order"
end
for _, c in ipairs({ "rename", "lock", "unlock", "trust", "untrust", "transfer", "release" }) do
  GROUPS[c] = "manage"
end

-- Returns "interact", "order" or "manage"; raises an error for an unknown command.
function M.command_group(cmd)
  local g = GROUPS[cmd]
  if not g then
    error("unknown command " .. tostring(cmd), 2)
  end
  return g
end

local function index_of(list, v)
  for i, x in ipairs(list) do
    if x == v then
      return i
    end
  end
  return nil
end

function M.is_owner(p, player)
  return player ~= nil and player ~= "" and p.owner == player
end
local is_owner = M.is_owner

function M.is_trusted(p, player)
  return player ~= nil and player ~= "" and index_of(p.trusted, player) ~= nil
end
local is_trusted = M.is_trusted

function M.can_interact(p, player)
  return not p.locked or is_owner(p, player) or is_trusted(p, player)
end

-- Returns "ok", "no_access" (interact) or "not_owner" (order, manage).
function M.authorize(cmd, p, player, trusted_can_order)
  local g = M.command_group(cmd)
  if g == "interact" then
    return M.can_interact(p, player) and "ok" or "no_access"
  end
  if g == "order" then
    if is_owner(p, player) then
      return "ok"
    end
    return (trusted_can_order and is_trusted(p, player)) and "ok" or "not_owner"
  end
  return is_owner(p, player) and "ok" or "not_owner"
end

function M.grant(p, player)
  player = safe_id(player)
  if player == "" or player == p.owner or index_of(p.trusted, player) then
    return false
  end
  p.trusted[#p.trusted + 1] = player
  return true
end

function M.revoke(p, player)
  local i = index_of(p.trusted, player)
  if i then
    table.remove(p.trusted, i)
    return true
  end
  return false
end

-- Returns "ok", "not_owner", "same_owner" or "recipient_at_limit".
function M.transfer(p, from_player, to_player, recipient_count, recipient_limit)
  if not is_owner(p, from_player) then
    return "not_owner"
  end
  to_player = safe_id(to_player)
  if to_player == "" or to_player == from_player then
    return "same_owner"
  end
  if recipient_count >= recipient_limit then
    return "recipient_at_limit"
  end
  p.owner = to_player
  local i = index_of(p.trusted, to_player)
  if i then
    table.remove(p.trusted, i)
  end
  return "ok"
end

-- ------------------------------------------------------------------ orders (SPEC 3.3)

-- Returns false (nothing changes) for Home without a home.
function M.set_mode(p, mode, spot)
  if mode == "home" and (p.home == nil or p.home == "") then
    return false
  end
  p.mode = mode
  p.stay = mode == "stay" and spot or nil
  return true
end

function M.send_to(p, spot)
  M.set_mode(p, "stay", spot)
end

-- Ids of the owner's pets, in roster order.
function M.owned_by(pets, owner)
  local out = {}
  for _, p in ipairs(pets) do
    if p.owner == owner then
      out[#out + 1] = p.id
    end
  end
  return out
end

return M
