-- Runs every conformance vector in vectors/ against the Lua client.
--
--     lua clients/lua/tests/run_vectors.lua        (from the repository root, Lua 5.4)
--
-- Prints the pass count per suite and exits non-zero on any failure. Vector files are parsed
-- with the client's own reader (petcore.json), which the save format needs anyway.

local here = (arg and arg[0] or ""):match("^(.*)[/\\][^/\\]*$") or "."
local lua_root = here .. "/.."
local repo_root = lua_root .. "/../.."
package.path = lua_root .. "/?.lua;" .. lua_root .. "/?/init.lua;" .. package.path

local pc = require("petcore")
local json = require("petcore.json")
local null = json.null

local TOL = 1e-6

-- ------------------------------------------------------------------ helpers

local function read_file(path)
  local f = assert(io.open(path, "rb"))
  local s = f:read("a")
  f:close()
  return s
end

local function describe(v)
  if type(v) == "table" and v ~= null then
    local ok, s = pcall(json.encode, v)
    return ok and s or tostring(v)
  end
  if type(v) == "string" then
    return string.format("%q", v)
  end
  return tostring(v)
end

local function check(cond, path, fmt, ...)
  if not cond then
    error({ msg = path .. ": " .. string.format(fmt, ...) }, 0)
  end
end

local function compare(exp, act, path)
  path = path or "$"
  if json.is_object(exp) then
    check(type(act) == "table" and act ~= null, path, "expected object, got %s", describe(act))
    for k, v in pairs(exp) do
      if v == null then
        check(act[k] == nil or act[k] == null, path .. "." .. k, "expected absent, got %s", describe(act[k]))
      else
        check(act[k] ~= nil, path .. "." .. k, "missing")
        compare(v, act[k], path .. "." .. k)
      end
    end
  elseif json.is_array(exp) then
    check(type(act) == "table" and act ~= null and #act == #exp, path, "expected %s, got %s",
      describe(exp), describe(act))
    for i = 1, #exp do
      compare(exp[i], act[i], string.format("%s[%d]", path, i - 1))
    end
  elseif exp == null then
    check(act == nil or act == null, path, "expected null, got %s", describe(act))
  elseif type(exp) == "number" then
    check(type(act) == "number", path, "expected number, got %s", describe(act))
    check(math.abs(exp - act) <= TOL, path, "expected %s, got %s", describe(exp), describe(act))
  else
    check(exp == act, path, "expected %s, got %s", describe(exp), describe(act))
  end
end

local function opt(v)
  if v == null then
    return nil
  end
  return v
end

local function snake(name)
  return (name:gsub("%u", function(c) return "_" .. c:lower() end))
end

local function with_rules(ctor, over)
  local t = {}
  for k, v in pairs(opt(over) or {}) do
    t[snake(k)] = v
  end
  return ctor(t)
end

local function num(v)
  if v == "NaN" then
    return 0.0 / 0.0
  end
  return v + 0.0
end

local function vec(a)
  return pc.Vec3.new(num(a[1]), num(a[2]), num(a[3]))
end

local function xyz(v)
  return { v.x, v.y, v.z }
end

local function state_from(obj)
  local doc = json.object({ version = 1 })
  for k, v in pairs(obj) do
    doc[k] = v
  end
  local s, code, msg = pc.read_save(json.encode(doc))
  assert(s, "state did not load: " .. tostring(code) .. " " .. tostring(msg))
  return s
end

local function pet_from(obj)
  return state_from(json.object({ pets = json.array({ obj }) })).pets[1]
end

local function state_json(s)
  return (json.decode(pc.write_save(s)))
end

local function pet_json(p)
  return state_json(pc.PetState.new({ pets = { p } })).pets[1]
end

local function list(a)
  local out = {}
  for i, v in ipairs(opt(a) or {}) do
    out[i] = v
  end
  return out
end

-- ------------------------------------------------------------------ ops

local OPS = {}

OPS["random.sequence"] = function(c)
  local r = pc.PetRandom.new(c.seed)
  local uints, doubles = {}, {}
  for i = 1, #c.expect.uints do
    uints[i] = r:next_uint()
  end
  r = pc.PetRandom.new(c.seed)
  for i = 1, #c.expect.doubles do
    doubles[i] = r:next_double()
  end
  compare(c.expect, { uints = uints, doubles = doubles })
end

OPS["random.ints"] = function(c)
  local r = pc.PetRandom.new(c.seed)
  local got = {}
  for i = 1, #c.expect do
    got[i] = r:next_int(c.n)
  end
  compare(c.expect, got)
end

OPS["random.hash3"] = function(c)
  compare(c.expect, pc.PetRandom.hash3(c.args[1], c.args[2], c.args[3]))
end

OPS["mode.parse"] = function(c)
  compare(c.expect, pc.parse_mode(opt(c.text), c.fallback))
end

OPS["mode.char"] = function(c)
  compare(c.expect, pc.mode_char(c.mode))
end

OPS["mode.nextHold"] = function(c)
  compare(c.expect, pc.next_hold_mode(c.mode, c.hasHome))
end

OPS["mode.effective"] = function(c)
  compare(c.expect, pc.effective_mode(c.mode, c.hasHome))
end

OPS["mode.set"] = function(c)
  local p = pet_from(c.pet)
  local ok = pc.set_mode(p, c.mode, vec(c.spot))
  compare(c.expect, { ok = ok, pet = pet_json(p) })
end

OPS["mode.send"] = function(c)
  local p = pet_from(c.pet)
  pc.send_to(p, vec(c.spot))
  compare(c.expect, { pet = pet_json(p) })
end

OPS["mood.clamp"] = function(c)
  compare(c.expect, pc.clamp_mood(num(c.value)))
end

OPS["mood.sad"] = function(c)
  compare(c.expect, pc.sad(c.value))
end

OPS["mood.run"] = function(c)
  local rules = with_rules(pc.MoodRules.new, c.rules)
  local s = state_from(c.state)
  for i, st in ipairs(c.steps) do
    local p = st.pet ~= nil and s:get(st.pet) or nil
    local got
    local d = st["do"]
    if d == "pat" then
      got = pc.pat(p, st.today, rules)
    elseif d == "feed" then
      got = pc.feed(s, p, st.today, rules)
    elseif d == "advance" then
      got = pc.advance_to(s, st.today, rules)
    elseif d == "hungry" then
      got = pc.hungry(p, st.today)
    elseif d == "wantsTreat" then
      got = pc.wants_treat(p, st.today, rules)
    elseif d == "check" then
      got = state_json(s)
    else
      error("unknown step " .. d)
    end
    compare(st.expect, got, string.format("step %d (%s)", i - 1, d))
  end
end

OPS["tame.check"] = function(c)
  local q = c.request
  local res = pc.tame_check(q.tameable, q.alreadyPet, q.enabled, q.petCount, q.petLimit, q.itemsHeld,
    q.itemsRequired)
  compare(c.expect, { result = res, endsSession = pc.tame_ends_session(res) })
end

OPS["tame.attempt"] = function(c)
  local a = pc.tame_attempt(num(c.chance), num(c.roll), c.cancelAfterFail)
  compare(c.expect, { tamed = a.tamed, itemsConsumed = a.items_consumed, endSession = a.end_session })
end

OPS["odds"] = function(c)
  compare(c.expect, pc.odds_succeeds(num(c.chance), num(c.roll)))
end

OPS["bond.run"] = function(c)
  local b = pc.Bond.new(with_rules(pc.BondRules.new, c.rules))
  for i, st in ipairs(c.steps) do
    local d = st["do"]
    local got
    if d == "feed" then
      got = b:feed(st.now, st.roll ~= nil and num(st.roll) or 0.0)
    elseif d == "trust" then
      got = b:trust(st.now)
    elseif d == "keepAway" then
      got = b:keep_away(st.now)
    elseif d == "remembers" then
      got = b:remembers(st.now)
    elseif d == "feeds" then
      got = b.feeds
    else
      error("unknown step " .. d)
    end
    compare(st.expect, got, string.format("step %d (%s)", i - 1, d))
  end
end

local function follow_input(d)
  return pc.FollowInput.new({
    mode = d.mode, pet = vec(d.pet), owner = vec(d.owner), owner_forward = vec(d.ownerForward),
    owner_speed = num(d.ownerSpeed), owner_in_vehicle = d.ownerInVehicle, has_home = d.hasHome,
    home = vec(d.home), has_stay = d.hasStay, stay = vec(d.stay), follow_distance = num(d.followDistance),
    home_when_away = d.homeWhenAway, path_broken = d.pathBroken, night = d.night,
  })
end

local function check_decision(exp, d, ctl, where)
  local e = json.object()
  for k, v in pairs(exp) do
    e[k] = v
  end
  local within = e.targetWithin
  e.targetWithin = nil
  compare(e, { act = d.act, pose = d.pose, target = xyz(d.target), speed = d.speed, reason = d.reason,
    awayAtHome = ctl.away_at_home }, where)
  if within then
    local r = pc.flat_distance(d.target, vec(within.centre))
    check(within.min - TOL <= r and r <= within.max + TOL, where, "target %.3f m from centre", r)
  end
end

OPS["follow.run"] = function(c)
  local ctl = pc.FollowController.new(c.seed, with_rules(pc.FollowRules.new, c.rules))
  for i, st in ipairs(c.steps) do
    if st["do"] == "recall" then
      ctl:recall()
    else
      local d = {}
      for k, v in pairs(c.base) do
        d[k] = v
      end
      for k, v in pairs(st.input) do
        d[k] = v
      end
      local inp = follow_input(d)
      for k = 1, st["repeat"] or 1 do
        local dec = ctl:tick(inp, num(st.dt))
        check_decision(st.expect, dec, ctl, string.format("step %d tick %d", i - 1, k - 1))
      end
    end
  end
end

OPS["follow.behind"] = function(c)
  compare(c.expect, xyz(pc.behind_of(follow_input(c.input))))
end

OPS["press.run"] = function(c)
  local p = pc.HoldPress.new()
  for i, st in ipairs(c.steps) do
    local d = st["do"]
    local got
    local checked = true
    if d == "rules" then
      p = pc.HoldPress.new(with_rules(pc.PressRules.new, st.rules))
      checked = false
    elseif d == "start" then
      p:start(st.id, st.now)
      checked = false
    elseif d == "cancel" then
      p:cancel()
      checked = false
    elseif d == "tick" then
      got = p:tick(st.now, st.keyDown, st.onPet)
    elseif d == "fill" then
      got = p:fill(st.now)
    elseif d == "active" then
      got = p:active()
    elseif d == "id" then
      got = p.id
    else
      error("unknown step " .. d)
    end
    if checked then
      compare(st.expect, got, string.format("step %d (%s)", i - 1, d))
    end
  end
end

OPS["send.validate"] = function(c)
  local res, target = pc.validate_send(vec(c.from), c.hit, vec(c.hitPoint), num(c.normalY), c.sampled,
    vec(c.navPoint))
  compare(c.expect, { result = res, target = xyz(target) })
end

OPS["send.pick"] = function(c)
  local cands = {}
  for i, p in ipairs(c.pets) do
    cands[i] = { id = opt(p.id), mode = p.mode, distance = num(p.distance) }
  end
  compare(c.expect, pc.pick_send(cands, c.all))
end

OPS["send.spread"] = function(c)
  -- the vectors' index is 0-based; the Lua API's is 1-based
  compare(c.expect, xyz(pc.spread(vec(c.spot), c.index + 1, c.count)))
end

OPS["send.lookedAt"] = function(c)
  local pts = {}
  for i, p in ipairs(c.points) do
    pts[i] = vec(p)
  end
  local idx = pc.looked_at(vec(c.eye), vec(c.forward), pts)
  compare(c.expect, idx and idx - 1 or -1)
end

OPS["access.authorize"] = function(c)
  local rules = opt(c.rules) or {}
  compare(c.expect, pc.authorize(c.command, pet_from(c.pet), opt(c.player), rules.trustedCanOrder or false))
end

OPS["access.group"] = function(c)
  compare(c.expect, pc.command_group(c.command))
end

OPS["access.grant"] = function(c)
  local p = pet_from(c.pet)
  compare(c.expect, { changed = pc.grant(p, opt(c.player)), pet = pet_json(p) })
end

OPS["access.revoke"] = function(c)
  local p = pet_from(c.pet)
  compare(c.expect, { changed = pc.revoke(p, opt(c.player)), pet = pet_json(p) })
end

OPS["access.transfer"] = function(c)
  local p = pet_from(c.pet)
  local res = pc.transfer(p, opt(c.from), opt(c.to), c.recipientCount, c.recipientLimit)
  compare(c.expect, { result = res, pet = pet_json(p) })
end

OPS["access.ownedBy"] = function(c)
  local pets = {}
  for i, p in ipairs(c.pets) do
    pets[i] = pet_from(p)
  end
  compare(c.expect, pc.owned_by(pets, c.owner))
end

local function name_rules(c)
  return with_rules(pc.NameRules.new, c.rules)
end

OPS["name.clean"] = function(c)
  compare(c.expect, pc.clean_name(opt(c.raw), name_rules(c)))
end

OPS["name.validate"] = function(c)
  local res, name = pc.validate_name(opt(c.raw), list(c.taken), name_rules(c))
  compare(c.expect, { result = res, name = name })
end

OPS["name.default"] = function(c)
  compare(c.expect, pc.default_name(opt(c.owner), name_rules(c)))
end

OPS["name.suggest"] = function(c)
  compare(c.expect, pc.suggest_names(list(c.pool), c.count, c.seed, list(c.taken)))
end

OPS["id.safe"] = function(c)
  compare(c.expect, pc.safe_id(opt(c.raw)))
end

OPS["id.field"] = function(c)
  compare(c.expect, pc.field_text(opt(c.raw)))
end

OPS["id.new"] = function(c)
  compare(c.expect, pc.new_id(pc.PetRandom.new(c.seed), list(c.taken)))
end

OPS["roster.encode"] = function(c)
  local pets = {}
  for i, p in ipairs(c.pets) do
    pets[i] = pet_from(p)
  end
  compare(c.expect, pc.encode_roster(c.header, c.owner, pets, c.maxPets or 4))
end

OPS["roster.decode"] = function(c)
  local owner, pets = pc.decode_roster(c.header, c.line, c.maxPets or 4)
  if owner == nil then
    compare(c.expect, { ok = false })
    return
  end
  local js = {}
  for i, p in ipairs(pets) do
    js[i] = pet_json(p)
  end
  compare(c.expect, { ok = true, owner = owner, pets = js })
end

OPS["roster.f1"] = function(c)
  compare(c.expect, pc.f1(num(c.value)))
end

OPS["roster.round"] = function(c)
  compare(c.expect, pc.round_half_even(num(c.value)))
end

OPS["save.read"] = function(c)
  local src = c.text ~= nil and c.text or json.encode(c.doc)
  local o = opt(c.options) or {}
  local opts = pc.LoadOptions.new({ max_pets = o.maxPets or 64, mode_fallback = o.modeFallback or "follow" })
  local s, code = pc.read_save(src, opts)
  if s == nil then
    compare(c.expect, { error = code })
    return
  end
  check(c.expect.error == nil, "$", "expected error %s, loaded fine", tostring(c.expect.error))
  local written = pc.write_save(s)
  compare(c.expect, { state = json.decode(written) })
  -- a written save reads back to the same thing
  local again = pc.write_save((pc.read_save(written, opts)))
  compare(json.decode(written), json.decode(again), "round-trip")
end

-- ------------------------------------------------------------------ main

local SUITES = { "access", "commands", "follow", "ids", "modes", "mood", "naming", "random", "roster", "save",
  "taming" }

local function vector_files()
  local dir = repo_root .. "/vectors"
  local files = {}
  local ok, p = pcall(io.popen, 'ls "' .. dir .. '" 2>/dev/null')
  if ok and p then
    for line in p:lines() do
      if line:match("%.json$") then
        files[#files + 1] = dir .. "/" .. line
      end
    end
    p:close()
  end
  if #files == 0 then
    for _, s in ipairs(SUITES) do
      files[#files + 1] = dir .. "/" .. s .. ".json"
    end
  end
  table.sort(files)
  return files
end

local passed, failed = 0, 0
for _, path in ipairs(vector_files()) do
  local doc = assert(json.decode(read_file(path)))
  local sp, sf = 0, 0
  for _, case in ipairs(doc.cases) do
    local fn = OPS[case.op]
    local ok, err
    if fn == nil then
      ok, err = false, "no runner for op " .. tostring(case.op)
    else
      ok, err = pcall(fn, case)
    end
    if ok then
      sp = sp + 1
    else
      sf = sf + 1
      if type(err) == "table" then
        err = err.msg
      end
      print(string.format("FAIL %s / %s: %s", doc.suite, case.name, tostring(err)))
    end
  end
  print(string.format("%-9s %3d/%d", doc.suite, sp, sp + sf))
  passed, failed = passed + sp, failed + sf
end
print(string.format("%d passed, %d failed", passed, failed))
os.exit(failed == 0 and 0 or 1)
