-- Roster line and save file (SPEC sections 11 and 12). Both work on strings: the game does the
-- file and network I/O.

local model = require("petcore.model")
local rules = require("petcore.rules")
local json = require("petcore.json")
local text = require("petcore.text")

local M = {}

local safe_id, field_text, clean_name = model.safe_id, model.field_text, model.clean_name
local clamp_mood = rules.clamp_mood
local floor = math.floor

M.DEFAULT_HEADER = "PC1"
M.ROSTER_MAX_LENGTH = 1024
M.DEFAULT_MAX_PETS = 4
M.FORMAT_NAME = "pet-core"

-- Rounds half to even; NaN gives 0. Returns an integer when it fits, else the (whole) float.
function M.round_half_even(v)
  if v ~= v then
    return 0
  end
  if math.type(v) == "integer" or v == math.huge or v == -math.huge then
    return v
  end
  local f = floor(v)
  local diff = v - f
  local r
  if diff < 0.5 then
    r = f
  elseif diff > 0.5 then
    r = f + 1
  else
    r = (f % 2 == 0) and f or f + 1
  end
  return math.tointeger(r) or r
end
local round_half_even = M.round_half_even

local function int_string(v)
  if math.type(v) == "integer" then
    return string.format("%d", v)
  end
  return string.format("%.0f", v)
end

-- One decimal, halves away from zero: k = floor(|v| * 10 + 0.5) in doubles, printed k/10 "." k%10.
function M.f1(v)
  local k = floor(math.abs(v) * 10.0 + 0.5)
  local sign = (v < 0 and k ~= 0) and "-" or ""
  return sign .. int_string(k // 10) .. "." .. int_string(k % 10)
end
local f1 = M.f1

-- HEADER|owner|id,kind,mode,name,home,happiness,stay;...  (at most max_pets pets)
function M.encode_roster(header, owner, pets, max_pets)
  max_pets = max_pets or M.DEFAULT_MAX_PETS
  local items = {}
  for k, p in ipairs(pets) do
    if k > max_pets then
      break
    end
    local stay = "-"
    if p.stay ~= nil then
      stay = f1(p.stay.x) .. ":" .. f1(p.stay.y) .. ":" .. f1(p.stay.z)
    end
    items[k] = table.concat({ safe_id(p.id), field_text(p.kind), model.mode_char(p.mode), clean_name(p.name),
      safe_id(p.home), int_string(round_half_even(p.happiness)), stay }, ",")
  end
  return (header or M.DEFAULT_HEADER) .. "|" .. safe_id(owner) .. "|" .. table.concat(items, ";")
end

-- An optional sign and ASCII digits that fit 32 bits.
local function int_text(s)
  local digits = s:match("^[+-]?(%d+)$")
  if not digits then
    return false
  end
  digits = digits:gsub("^0+", "")
  return #digits < 10 or (#digits == 10 and digits <= "2147483647")
end

-- [+-]?(digits[.digits*] | .digits)([eE][+-]?digits)?
local function plain_number(s)
  local rest = s:gsub("^[+-]", "", 1)
  local mant, exp = rest:match("^([%d.]+)(.*)$")
  if not mant then
    return false
  end
  if not (mant:find("^%d+$") or mant:find("^%d+%.%d*$") or mant:find("^%.%d+$")) then
    return false
  end
  return exp == "" or exp:find("^[eE][+-]?%d+$") ~= nil
end

-- A plain decimal number, finite and under 100000 in size, else nil.
local function coord(s)
  if not plain_number(s) then
    return nil
  end
  local v = tonumber(s)
  if v == nil then
    return nil
  end
  v = v + 0.0
  return model.finite(v, 100000) and v or nil
end

-- Returns owner, pets, or nil when the line is not a roster with this header.
function M.decode_roster(header, line, max_pets)
  max_pets = max_pets or M.DEFAULT_MAX_PETS
  header = header or M.DEFAULT_HEADER
  if type(line) ~= "string" or line == "" or text.length(line) > M.ROSTER_MAX_LENGTH then
    return nil
  end
  local parts = text.split(line, "|")
  if #parts ~= 3 or parts[1] ~= header then
    return nil
  end
  local owner = safe_id(parts[2])
  if owner == "" then
    return nil
  end
  local pets = {}
  if parts[3] == "" then
    return owner, pets
  end
  for _, item in ipairs(text.split(parts[3], ";")) do
    if #pets >= max_pets then
      break
    end
    local f = text.split(item, ",")
    if #f >= 7 then
      local p = model.PetRecord.new({ id = safe_id(f[1]), owner = owner, kind = field_text(f[2]),
        mode = model.parse_mode(f[3], "follow"), name = clean_name(f[4]), home = safe_id(f[5]) })
      if p.id ~= "" and p.name ~= "" then
        if int_text(f[6]) then
          p.happiness = clamp_mood(tonumber(f[6]) + 0.0)
        end
        if f[7] ~= "-" then
          local xyz = text.split(f[7], ":")
          if #xyz == 3 then
            local x, y, z = coord(xyz[1]), coord(xyz[2]), coord(xyz[3])
            if x and y and z then
              p.stay = model.Vec3.new(x, y, z)
            end
          end
        end
        pets[#pets + 1] = p
      end
    end
  end
  return owner, pets
end

-- ------------------------------------------------------------------ save file (SPEC 12)

-- LoadOptions.new{ max_pets = 64, mode_fallback = "follow", mood = MoodRules, names = NameRules }
M.LoadOptions = {}
function M.LoadOptions.new(fields)
  return model.with_defaults("LoadOptions",
    { max_pets = 64, mode_fallback = "follow", mood = model.DEFAULT_MOOD, names = model.DEFAULT_NAMES }, fields)
end

local function num(d, k)
  local v = d[k]
  return type(v) == "number" and v or nil
end

local function int(d, k, fallback)
  local v = num(d, k)
  if v == nil or v ~= v or v == math.huge or v == -math.huge then
    return fallback
  end
  return round_half_even(v)
end

local function str(d, k)
  local v = d[k]
  return type(v) == "string" and v or ""
end

local function clamp(v, lo, hi)
  if v < lo then
    return lo
  end
  if v > hi then
    return hi
  end
  return v
end

local enc_s, enc_n = json.encode_string, json.encode_number

-- Writes a state as save-format JSON text (always the current version).
function M.write_save(state)
  local pets = {}
  for k, p in ipairs(state.pets) do
    local o = {
      '{"id":', enc_s(p.id), ',"owner":', enc_s(p.owner), ',"name":', enc_s(p.name),
      ',"kind":', enc_s(p.kind), ',"mode":', enc_s(p.mode), ',"happiness":', enc_n(p.happiness),
      ',"home":', enc_s(p.home),
    }
    if p.stay ~= nil then
      o[#o + 1] = ',"stay":[' .. enc_n(p.stay.x) .. "," .. enc_n(p.stay.y) .. "," .. enc_n(p.stay.z) .. "]"
    end
    local trusted = {}
    for n, t in ipairs(p.trusted) do
      trusted[n] = enc_s(t)
    end
    local keys = {}
    for key in pairs(p.extra) do
      keys[#keys + 1] = key
    end
    table.sort(keys)
    local extra = {}
    for n, key in ipairs(keys) do
      extra[n] = enc_s(key) .. ":" .. enc_s(p.extra[key])
    end
    o[#o + 1] = ',"fedDay":' .. enc_n(p.fed_day) .. ',"treatsDay":' .. enc_n(p.treats_day)
      .. ',"treatsToday":' .. enc_n(p.treats_today) .. ',"petDay":' .. enc_n(p.pet_day)
      .. ',"petsToday":' .. enc_n(p.pets_today) .. ',"adoptedDay":' .. enc_n(p.adopted_day)
      .. ',"locked":' .. (p.locked and "true" or "false")
      .. ',"trusted":[' .. table.concat(trusted, ",") .. "]"
      .. ',"extra":{' .. table.concat(extra, ",") .. "}}"
    pets[k] = table.concat(o)
  end
  return '{"format":"pet-core","version":' .. M.CURRENT_VERSION_TEXT .. ',"treats":' .. enc_n(state.treats)
    .. ',"lastDay":' .. enc_n(state.last_day) .. ',"pets":[' .. table.concat(pets, ",") .. "]}"
end
M.CURRENT_VERSION_TEXT = tostring(model.CURRENT_VERSION)

local function fail(code, message)
  return nil, code, message
end

-- Reads save-format JSON text. Returns a PetState, or nil, an error code ("not_json",
-- "not_object", "wrong_format", "no_version", "too_new") and a message.
function M.read_save(src, o)
  o = o or M.LoadOptions.new()
  local root, err = json.decode(src)
  if root == nil then
    return fail("not_json", err)
  end
  if not json.is_object(root) then
    return fail("not_object", "save is not a JSON object")
  end
  local format = root.format
  if format ~= nil and format ~= json.null and format ~= M.FORMAT_NAME then
    return fail("wrong_format", "save is not a pet-core save")
  end
  local version = int(root, "version", -1)
  if version < 1 then
    return fail("no_version", "save has no version")
  end
  if version > model.CURRENT_VERSION then
    return fail("too_new", "save is version " .. int_string(version) .. ", newer than this library")
  end
  local s = model.PetState.new({
    treats = clamp(int(root, "treats", 0), model.UNLIMITED_TREATS, model.MAX_TREATS),
    last_day = math.max(-1, int(root, "lastDay", -1)),
  })
  local pets = root.pets
  if not json.is_array(pets) then
    return s
  end
  local mood, names = o.mood, o.names
  for _, d in ipairs(pets) do
    if #s.pets >= o.max_pets then
      break
    end
    if json.is_object(d) then
      local h = num(d, "happiness")
      local p = model.PetRecord.new({
        id = safe_id(str(d, "id")), owner = safe_id(str(d, "owner")), name = clean_name(str(d, "name"), names),
        kind = field_text(str(d, "kind")), mode = model.parse_mode(str(d, "mode"), o.mode_fallback),
        happiness = clamp_mood((h == nil and mood.start or h) + 0.0, mood), home = safe_id(str(d, "home")),
        fed_day = math.max(-1, int(d, "fedDay", -1)), treats_day = math.max(-1, int(d, "treatsDay", -1)),
        treats_today = clamp(int(d, "treatsToday", 0), 0, mood.max_treats_per_day),
        pet_day = math.max(-1, int(d, "petDay", -1)), pets_today = clamp(int(d, "petsToday", 0), 0, 1000),
        adopted_day = math.max(0, int(d, "adoptedDay", 0)),
        locked = d.locked == true,
      })
      if p.id ~= "" and p.name ~= "" and s:get(p.id) == nil then
        local stay = d.stay
        if json.is_array(stay) and #stay == 3 and type(stay[1]) == "number" and type(stay[2]) == "number"
            and type(stay[3]) == "number" then
          local v = model.Vec3.new(stay[1] + 0.0, stay[2] + 0.0, stay[3] + 0.0)
          if v:is_finite(100000) then
            p.stay = v
          end
        end
        if json.is_array(d.trusted) then
          for _, t in ipairs(d.trusted) do
            if type(t) == "string" then
              local tid = safe_id(t)
              if tid ~= "" and tid ~= p.owner then
                local seen = false
                for _, x in ipairs(p.trusted) do
                  if x == tid then
                    seen = true
                    break
                  end
                end
                if not seen then
                  p.trusted[#p.trusted + 1] = tid
                end
              end
            end
          end
        end
        if json.is_object(d.extra) then
          for k, v in pairs(d.extra) do
            if type(v) == "string" then
              p.extra[k] = v
            end
          end
        end
        s.pets[#s.pets + 1] = p
      end
    end
  end
  return s
end

return M
