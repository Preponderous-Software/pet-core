-- Pet record, state, modes, the shared random source, ids and naming (SPEC sections 2, 3, 8, 10).

local text = require("petcore.text")

local M = {}

local floor, sqrt = math.floor, math.sqrt

local function isnan(v)
  return v ~= v
end

-- Copies defaults, then the fields of overrides that the defaults know. Unknown fields raise
-- an error so a typo in a rules table is caught early.
local function with_defaults(kind, defaults, overrides)
  local t = {}
  for k, v in pairs(defaults) do
    t[k] = v
  end
  for k, v in pairs(overrides or {}) do
    if defaults[k] == nil then
      error("unknown field " .. tostring(k) .. " for " .. kind, 3)
    end
    t[k] = v
  end
  return t
end
M.with_defaults = with_defaults

-- ------------------------------------------------------------------ Vec3

local Vec3 = {}
Vec3.__index = Vec3
M.Vec3 = Vec3

function Vec3.new(x, y, z)
  return setmetatable({ x = x or 0.0, y = y or 0.0, z = z or 0.0 }, Vec3)
end

function Vec3.__add(a, b)
  return Vec3.new(a.x + b.x, a.y + b.y, a.z + b.z)
end

function Vec3.__sub(a, b)
  return Vec3.new(a.x - b.x, a.y - b.y, a.z - b.z)
end

function Vec3.__eq(a, b)
  return a.x == b.x and a.y == b.y and a.z == b.z
end

function Vec3.__tostring(v)
  return string.format("Vec3(%s, %s, %s)", v.x, v.y, v.z)
end

function Vec3:scale(k)
  return Vec3.new(self.x * k, self.y * k, self.z * k)
end

function Vec3:length()
  return sqrt(self.x * self.x + self.y * self.y + self.z * self.z)
end

function Vec3:flat_length()
  return sqrt(self.x * self.x + self.z * self.z)
end

function Vec3:flat_normalized()
  local n = self:flat_length()
  if n < 1e-5 then
    return M.ZERO
  end
  return Vec3.new(self.x / n, 0.0, self.z / n)
end

local function finite(v, limit)
  return not isnan(v) and v ~= math.huge and v ~= -math.huge and math.abs(v) < limit
end
M.finite = finite

function Vec3:is_finite(limit)
  return finite(self.x, limit) and finite(self.y, limit) and finite(self.z, limit)
end

M.ZERO = Vec3.new(0.0, 0.0, 0.0)

function M.distance(a, b)
  return (a - b):length()
end

function M.flat_distance(a, b)
  return (a - b):flat_length()
end

-- ------------------------------------------------------------------ modes (SPEC 3)

-- Modes are the strings "follow", "stay", "wander" and "home" (their wire names).
M.PetMode = { FOLLOW = "follow", STAY = "stay", WANDER = "wander", HOME = "home" }
local FOLLOW, STAY, WANDER, HOME = "follow", "stay", "wander", "home"

local MODE_WORDS = {
  follow = FOLLOW, following = FOLLOW, f = FOLLOW,
  stay = STAY, staying = STAY, s = STAY,
  wander = WANDER, wandering = WANDER, w = WANDER,
  home = HOME, h = HOME,
}

function M.parse_mode(s, fallback)
  if type(s) ~= "string" then
    return fallback
  end
  local key = text.lower((s:gsub("^%s+", ""):gsub("%s+$", "")))
  return MODE_WORDS[key] or fallback
end

function M.mode_char(mode)
  return mode:sub(1, 1)
end

function M.next_hold_mode(mode, has_home)
  if mode == FOLLOW then
    return STAY
  end
  if mode == STAY then
    return has_home and HOME or FOLLOW
  end
  return FOLLOW
end

function M.effective_mode(mode, has_home)
  if mode == HOME and not has_home then
    return STAY
  end
  return mode
end

-- ------------------------------------------------------------------ mood rules (SPEC 4)

local MOOD_DEFAULTS = {
  start = 70.0, max = 100.0, pet_gain = 3.0, max_pets_per_day = 5, meal_gain = 15.0,
  snack_gain = 4.0, max_treats_per_day = 3, hungry_day_loss = 12.0, max_catch_up_days = 7,
  sad_below = 30.0,
}

M.MoodRules = {}
function M.MoodRules.new(overrides)
  return with_defaults("MoodRules", MOOD_DEFAULTS, overrides)
end

M.DEFAULT_MOOD = M.MoodRules.new()

-- ------------------------------------------------------------------ pet record and state (SPEC 2)

local PET_DEFAULTS = {
  id = "", owner = "", name = "", kind = "", mode = FOLLOW, happiness = 70.0, home = "",
  stay = false, fed_day = -1, treats_day = -1, treats_today = 0, pet_day = -1, pets_today = 0,
  adopted_day = 0, locked = false, trusted = false, extra = false,
}

local PetRecord = {}
PetRecord.__index = PetRecord
M.PetRecord = PetRecord

-- PetRecord.new{ id = "p1", name = "Rex", ... }. `stay` is a Vec3 or nil; `trusted` a list of
-- ids; `extra` a table of string to string.
function PetRecord.new(fields)
  local p = with_defaults("PetRecord", PET_DEFAULTS, fields)
  if p.stay == false then
    p.stay = nil
  end
  p.trusted = p.trusted or {}
  p.extra = p.extra or {}
  return setmetatable(p, PetRecord)
end

function PetRecord:has_home()
  return self.home ~= nil and self.home ~= ""
end

M.UNLIMITED_TREATS = -1
M.MAX_TREATS = 999
M.CURRENT_VERSION = 1

local PetState = {}
PetState.__index = PetState
M.PetState = PetState

-- PetState.new{ treats = 0, last_day = -1, pets = { ... } }
function PetState.new(fields)
  fields = fields or {}
  return setmetatable({
    treats = fields.treats or 0,
    last_day = fields.last_day or -1,
    pets = fields.pets or {},
  }, PetState)
end

function PetState:get(pet_id)
  for _, p in ipairs(self.pets) do
    if p.id == pet_id then
      return p
    end
  end
  return nil
end

function PetState:names(owner)
  local out = {}
  for _, p in ipairs(self.pets) do
    if owner == nil or p.owner == owner then
      out[#out + 1] = p.name
    end
  end
  return out
end

function PetState:count_owned_by(owner)
  local n = 0
  for _, p in ipairs(self.pets) do
    if p.owner == owner then
      n = n + 1
    end
  end
  return n
end

-- ------------------------------------------------------------------ PetRandom (SPEC 10)

local MASK = 0xFFFFFFFF

-- mulberry32 on a 32-bit state: the same numbers for a seed in every client. Lua 5.4 integers
-- are 64-bit and wrap on overflow, so every step is masked back to 32 bits.
local PetRandom = {}
PetRandom.__index = PetRandom
M.PetRandom = PetRandom

local function to_int(v)
  return math.tointeger(v) or floor(v)
end

function PetRandom.new(seed)
  return setmetatable({ state = to_int(seed) & MASK }, PetRandom)
end

function PetRandom:next_uint()
  local s = (self.state + 0x6D2B79F5) & MASK
  self.state = s
  local t = s
  t = ((t ~ (t >> 15)) * (t | 1)) & MASK
  t = (t ~ ((t + (((t ~ (t >> 7)) * (t | 61)) & MASK)) & MASK)) & MASK
  return (t ~ (t >> 14)) & MASK
end

function PetRandom:next_double()
  return self:next_uint() / 4294967296.0
end

function PetRandom:next_int(n)
  if n <= 0 then
    return 0
  end
  return floor(self:next_double() * n)
end

function PetRandom.hash3(a, b, c)
  local h = 2166136261
  for _, v in ipairs({ a, b, c }) do
    h = ((h ~ (to_int(v) & MASK)) * 16777619) & MASK
  end
  h = h ~ (h >> 15)
  h = (h * 2246822519) & MASK
  h = h ~ (h >> 13)
  return (h & 0xFFFFFF) / 16777216.0
end

-- ------------------------------------------------------------------ ids (SPEC 2.1)

M.ID_MAX_LENGTH = 64

-- Keeps letters, digits, _ and -; stops at 64 UTF-16 code units.
function M.safe_id(s)
  if type(s) ~= "string" or s == "" then
    return ""
  end
  local out, n = {}, 0
  for _, cp in ipairs(text.codepoints(s)) do
    if n >= M.ID_MAX_LENGTH then
      break
    end
    if text.is_word(cp) or cp == 95 or cp == 45 then
      local u = text.units(cp)
      if n + u > M.ID_MAX_LENGTH then
        break
      end
      out[#out + 1] = utf8.char(cp)
      n = n + u
    end
  end
  return table.concat(out)
end

-- Keeps letters, digits, ., - and _ (no length cap).
function M.field_text(s)
  if type(s) ~= "string" or s == "" then
    return ""
  end
  local out = {}
  for _, cp in ipairs(text.codepoints(s)) do
    if text.is_word(cp) or cp == 46 or cp == 45 or cp == 95 then
      out[#out + 1] = utf8.char(cp)
    end
  end
  return table.concat(out)
end

-- "p" and six hex digits from rng, drawn again while in taken (a list or a set of ids).
function M.new_id(rng, taken)
  local set = {}
  for k, v in pairs(taken or {}) do
    if type(k) == "number" then
      set[v] = true
    else
      set[k] = v and true or nil
    end
  end
  while true do
    local pid = string.format("p%06x", rng:next_int(0xFFFFFF))
    if not set[pid] then
      return pid
    end
  end
end

-- ------------------------------------------------------------------ naming (SPEC 8)

local NAME_DEFAULTS = {
  max_length = 16, extra_chars = " '-", reserved = false, default_template = "{owner}'s pet",
}

M.NameRules = {}
function M.NameRules.new(overrides)
  local r = with_defaults("NameRules", NAME_DEFAULTS, overrides)
  r.reserved = r.reserved or { "cancel" }
  return r
end

M.DEFAULT_NAMES = M.NameRules.new()

local function extra_set(r)
  local set = {}
  for _, cp in ipairs(text.codepoints(r.extra_chars or "")) do
    set[cp] = true
  end
  return set
end

-- Trims spaces (only U+0020) from both ends of a code point list.
local function strip_spaces(cps)
  local first, last = 1, #cps
  while first <= last and cps[first] == 32 do
    first = first + 1
  end
  while last >= first and cps[last] == 32 do
    last = last - 1
  end
  return table.move(cps, first, last, 1, {})
end

local function sanitize_cps(raw, r)
  if type(raw) ~= "string" or raw == "" then
    return {}
  end
  local extra = extra_set(r)
  local kept = {}
  for _, cp in ipairs(text.codepoints(raw)) do
    if text.is_word(cp) or extra[cp] then
      kept[#kept + 1] = cp
    end
  end
  return strip_spaces(kept)
end

local function units_of(cps)
  local n = 0
  for _, cp in ipairs(cps) do
    n = n + text.units(cp)
  end
  return n
end

function M.sanitize_name(raw, rules)
  return text.encode(sanitize_cps(raw, rules or M.DEFAULT_NAMES))
end

-- Sanitizes, then cuts to max_length (UTF-16 code units) and trims spaces again.
function M.clean_name(raw, rules)
  local r = rules or M.DEFAULT_NAMES
  local cps = sanitize_cps(raw, r)
  if units_of(cps) > r.max_length then
    local cut, n = {}, 0
    for _, cp in ipairs(cps) do
      n = n + text.units(cp)
      if n > r.max_length then
        break
      end
      cut[#cut + 1] = cp
    end
    cps = strip_spaces(cut)
  end
  return text.encode(cps)
end

function M.same_name(a, b)
  return text.lower(a or "") == text.lower(b or "")
end

-- Returns result, name: result is "ok", "empty", "too_long", "reserved" or "taken"; name is the
-- sanitized (never cut) name. `taken` is a list of the owner's other pet names.
function M.validate_name(raw, taken, rules)
  local r = rules or M.DEFAULT_NAMES
  local cps = sanitize_cps(raw, r)
  local name = text.encode(cps)
  if name == "" then
    return "empty", name
  end
  if units_of(cps) > r.max_length then
    return "too_long", name
  end
  for _, res in ipairs(r.reserved) do
    if M.same_name(res, name) then
      return "reserved", name
    end
  end
  for _, t in ipairs(taken or {}) do
    if M.same_name(t, name) then
      return "taken", name
    end
  end
  return "ok", name
end

function M.default_name(owner_name, rules)
  local r = rules or M.DEFAULT_NAMES
  local owner = type(owner_name) == "string" and owner_name or ""
  local filled = r.default_template:gsub("{owner}", function() return owner end)
  return M.clean_name(filled, r)
end

-- The pool minus taken names (the whole pool if all are taken), shuffled with PetRandom(seed),
-- first `count` kept.
function M.suggest_names(pool, count, seed, taken)
  local free = {}
  for _, n in ipairs(pool) do
    local used = false
    for _, t in ipairs(taken or {}) do
      if M.same_name(t, n) then
        used = true
        break
      end
    end
    if not used then
      free[#free + 1] = n
    end
  end
  if #free == 0 then
    free = table.move(pool, 1, #pool, 1, {})
  end
  local rng = PetRandom.new(seed)
  for i = #free - 1, 1, -1 do
    local j = rng:next_int(i + 1)
    free[i + 1], free[j + 1] = free[j + 1], free[i + 1]
  end
  local out = {}
  for k = 1, math.min(math.max(0, count), #free) do
    out[k] = free[k]
  end
  return out
end

return M
