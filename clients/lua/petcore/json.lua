-- A small JSON reader and writer for the save format (SPEC 12). Pure Lua 5.4.
--
-- decode(text) returns a value, or nil and an error message. Objects and arrays come back as
-- tables tagged with json.OBJECT or json.ARRAY metatables (json.is_object / json.is_array), and
-- JSON null is the json.null sentinel, so an array keeps its length and "absent" and "null"
-- stay apart. Integers without a fraction or exponent come back as Lua integers when they fit,
-- other numbers as floats. Like most readers it also accepts NaN, Infinity and -Infinity.
--
-- encode(value) writes compact JSON. Tables tagged by decode keep their kind; for other tables
-- an empty table or one with a [1] is an array, anything else an object (keys sorted).

local M = {}

M.null = setmetatable({}, { __tostring = function() return "null" end })
M.OBJECT = { __name = "json.object" }
M.ARRAY = { __name = "json.array" }

local null, OBJECT, ARRAY = M.null, M.OBJECT, M.ARRAY

function M.object(t)
  return setmetatable(t or {}, OBJECT)
end

function M.array(t)
  return setmetatable(t or {}, ARRAY)
end

function M.is_object(v)
  return type(v) == "table" and getmetatable(v) == OBJECT
end

function M.is_array(v)
  return type(v) == "table" and getmetatable(v) == ARRAY
end

-- ------------------------------------------------------------------ decode

local byte, sub, find, char = string.byte, string.sub, string.find, utf8.char

local ESCAPES = { [34] = '"', [92] = "\\", [47] = "/", [98] = "\b", [102] = "\f", [110] = "\n",
  [114] = "\r", [116] = "\t" }

local function fail(pos, what)
  error({ json_error = string.format("%s at byte %d", what, pos) }, 0)
end

local function skip(s, pos)
  local _, e = find(s, "^[ \t\n\r]*", pos)
  return e + 1
end

local decode_value

local function decode_string(s, pos)
  -- pos is just after the opening quote
  local parts, n = {}, 0
  local start = pos
  while true do
    local q = find(s, '["\\%c]', pos)
    if not q then
      fail(start, "unterminated string")
    end
    local c = byte(s, q)
    if c < 32 then
      fail(q, "control character in string")
    end
    if q > pos then
      n = n + 1
      parts[n] = sub(s, pos, q - 1)
    end
    if c == 34 then
      return table.concat(parts), q + 1
    end
    -- backslash
    local e = byte(s, q + 1)
    if e == 117 then
      local hex = sub(s, q + 2, q + 5)
      if not find(hex, "^%x%x%x%x$") then
        fail(q, "bad \\u escape")
      end
      local cp = tonumber(hex, 16)
      pos = q + 6
      if cp >= 0xD800 and cp <= 0xDBFF and sub(s, pos, pos + 1) == "\\u" then
        local hex2 = sub(s, pos + 2, pos + 5)
        local lo = find(hex2, "^%x%x%x%x$") and tonumber(hex2, 16)
        if lo and lo >= 0xDC00 and lo <= 0xDFFF then
          cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00)
          pos = pos + 6
        end
      end
      n = n + 1
      parts[n] = char(cp)
    elseif ESCAPES[e] then
      n = n + 1
      parts[n] = ESCAPES[e]
      pos = q + 2
    else
      fail(q, "bad escape")
    end
  end
end

local function decode_number(s, pos)
  local int, frac, exp = s:match("^(-?%d+)(%.?%d*)([eE]?[-+]?%d*)", pos)
  if not int or not (find(int, "^-?0$") or find(int, "^-?[1-9]%d*$"))
      or not (frac == "" or find(frac, "^%.%d+$"))
      or not (exp == "" or find(exp, "^[eE][-+]?%d+$")) then
    fail(pos, "bad number")
  end
  local num = int .. frac .. exp
  local v
  if frac == "" and exp == "" then
    v = math.tointeger(tonumber(num)) or tonumber(num .. ".0")
  else
    v = tonumber(num)
  end
  return v, pos + #num
end

local LITERALS = {
  { "true", true }, { "false", false }, { "null", null }, { "NaN", 0.0 / 0.0 },
  { "Infinity", math.huge }, { "-Infinity", -math.huge },
}

decode_value = function(s, pos, depth)
  if depth > 512 then
    fail(pos, "nested too deeply")
  end
  pos = skip(s, pos)
  local c = byte(s, pos)
  if c == 123 then -- {
    local obj = setmetatable({}, OBJECT)
    pos = skip(s, pos + 1)
    if byte(s, pos) == 125 then
      return obj, pos + 1
    end
    while true do
      if byte(s, pos) ~= 34 then
        fail(pos, "expected a key")
      end
      local key
      key, pos = decode_string(s, pos + 1)
      pos = skip(s, pos)
      if byte(s, pos) ~= 58 then
        fail(pos, "expected ':'")
      end
      local v
      v, pos = decode_value(s, pos + 1, depth + 1)
      obj[key] = v
      pos = skip(s, pos)
      local d = byte(s, pos)
      if d == 125 then
        return obj, pos + 1
      elseif d ~= 44 then
        fail(pos, "expected ',' or '}'")
      end
      pos = skip(s, pos + 1)
    end
  elseif c == 91 then -- [
    local arr = setmetatable({}, ARRAY)
    pos = skip(s, pos + 1)
    if byte(s, pos) == 93 then
      return arr, pos + 1
    end
    local n = 0
    while true do
      local v
      v, pos = decode_value(s, pos, depth + 1)
      n = n + 1
      arr[n] = v
      pos = skip(s, pos)
      local d = byte(s, pos)
      if d == 93 then
        return arr, pos + 1
      elseif d ~= 44 then
        fail(pos, "expected ',' or ']'")
      end
      pos = pos + 1
    end
  elseif c == 34 then
    return decode_string(s, pos + 1)
  elseif c == 45 and sub(s, pos, pos + 8) == "-Infinity" then
    return -math.huge, pos + 9
  elseif c == 45 or (c and c >= 48 and c <= 57) then
    return decode_number(s, pos)
  end
  for _, lit in ipairs(LITERALS) do
    if sub(s, pos, pos + #lit[1] - 1) == lit[1] then
      return lit[2], pos + #lit[1]
    end
  end
  fail(pos, c and "unexpected character" or "unexpected end")
end

-- Returns the value, or nil and a message.
function M.decode(text)
  if type(text) ~= "string" then
    return nil, "not a string"
  end
  local ok, v, pos = pcall(decode_value, text, 1, 0)
  if not ok then
    if type(v) == "table" and v.json_error then
      return nil, v.json_error
    end
    error(v, 0)
  end
  pos = skip(text, pos)
  if pos <= #text then
    return nil, string.format("extra data at byte %d", pos)
  end
  return v
end

-- ------------------------------------------------------------------ encode

local ESCAPE_OUT = { ['"'] = '\\"', ["\\"] = "\\\\", ["\b"] = "\\b", ["\f"] = "\\f", ["\n"] = "\\n",
  ["\r"] = "\\r", ["\t"] = "\\t" }

function M.encode_string(s)
  return '"' .. s:gsub('[%c"\\]', function(c)
    return ESCAPE_OUT[c] or string.format("\\u%04x", byte(c))
  end) .. '"'
end

-- Numbers: integers as integers, floats in the shortest form that reads back exactly.
function M.encode_number(v)
  if math.type(v) == "integer" then
    return string.format("%d", v)
  end
  if v ~= v then
    return "NaN"
  end
  if v == math.huge then
    return "Infinity"
  end
  if v == -math.huge then
    return "-Infinity"
  end
  if v == math.floor(v) and math.abs(v) < 1e16 then
    return string.format("%.1f", v)
  end
  for p = 15, 17 do
    local s = string.format("%." .. p .. "g", v)
    if tonumber(s) == v then
      return s
    end
  end
  return string.format("%.17g", v)
end

local function encode_value(v, out)
  local t = type(v)
  if v == nil or v == null then
    out[#out + 1] = "null"
  elseif t == "boolean" then
    out[#out + 1] = v and "true" or "false"
  elseif t == "number" then
    out[#out + 1] = M.encode_number(v)
  elseif t == "string" then
    out[#out + 1] = M.encode_string(v)
  elseif t == "table" then
    local mt = getmetatable(v)
    local is_arr = mt == ARRAY or (mt ~= OBJECT and (next(v) == nil or v[1] ~= nil))
    if is_arr then
      out[#out + 1] = "["
      for k = 1, #v do
        if k > 1 then
          out[#out + 1] = ","
        end
        encode_value(v[k], out)
      end
      out[#out + 1] = "]"
    else
      local keys = {}
      for k in pairs(v) do
        keys[#keys + 1] = k
      end
      table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
      out[#out + 1] = "{"
      for n, key in ipairs(keys) do
        if n > 1 then
          out[#out + 1] = ","
        end
        out[#out + 1] = M.encode_string(tostring(key))
        out[#out + 1] = ":"
        encode_value(v[key], out)
      end
      out[#out + 1] = "}"
    end
  else
    error("cannot encode a " .. t, 2)
  end
end

function M.encode(v)
  local out = {}
  encode_value(v, out)
  return table.concat(out)
end

return M
