-- Unicode helpers for UTF-8 strings: code point iteration, letter/digit tests, lower-casing
-- and UTF-16 lengths (SPEC 2.1 and 8). Pure Lua 5.4; data in petcore.unicode.

local U = require("petcore.unicode")

local M = {}

local WORD, LOWER, LOWER_MULTI = U.WORD, U.LOWER, U.LOWER_MULTI
local char = utf8.char

-- Decodes s into a list of code points. Bytes that are not valid UTF-8 become U+FFFD, so
-- text from a game never raises an error here. Surrogates encoded as three bytes (as the JSON
-- reader writes a lone \uD800) are kept as their code point.
function M.codepoints(s)
  local out, n, i, len = {}, 0, 1, #s
  while i <= len do
    local c = s:byte(i)
    local cp, size
    if c < 0x80 then
      cp, size = c, 1
    elseif c >= 0xC2 and c <= 0xDF then
      size = 2
    elseif c >= 0xE0 and c <= 0xEF then
      size = 3
    elseif c >= 0xF0 and c <= 0xF4 then
      size = 4
    end
    if size and size > 1 then
      if i + size - 1 > len then
        size = nil
      else
        cp = c & (0xFF >> (size + 1))
        for k = i + 1, i + size - 1 do
          local b = s:byte(k)
          if b & 0xC0 ~= 0x80 then
            size = nil
            break
          end
          cp = (cp << 6) | (b & 0x3F)
        end
        if size and ((size == 3 and cp < 0x800) or (size == 4 and (cp < 0x10000 or cp > 0x10FFFF))) then
          size = nil
        end
      end
    end
    n = n + 1
    if size then
      out[n] = cp
      i = i + size
    else
      out[n] = 0xFFFD
      i = i + 1
    end
  end
  return out
end

function M.encode(cps, first, last)
  local parts = {}
  for k = first or 1, last or #cps do
    parts[#parts + 1] = char(cps[k])
  end
  return table.concat(parts)
end

local function in_ranges(r, cp)
  local lo, hi = 1, #r // 2
  while lo <= hi do
    local mid = (lo + hi) // 2
    local a, b = r[2 * mid - 1], r[2 * mid]
    if cp < a then
      hi = mid - 1
    elseif cp > b then
      lo = mid + 1
    else
      return true
    end
  end
  return false
end

-- Letters (categories L*) and decimal digits (Nd).
function M.is_word(cp)
  if cp < 0x80 then
    return (cp >= 48 and cp <= 57) or (cp >= 65 and cp <= 90) or (cp >= 97 and cp <= 122)
  end
  return in_ranges(WORD, cp)
end

local function lower_cp(cp)
  if cp >= 65 and cp <= 90 then
    return cp + 32
  end
  if cp < 0x80 then
    return cp
  end
  local lo, hi = 1, #LOWER // 4
  while lo <= hi do
    local mid = (lo + hi) // 2
    local base = 4 * mid - 3
    local a, b = LOWER[base], LOWER[base + 1]
    if cp < a then
      hi = mid - 1
    elseif cp > b then
      lo = mid + 1
    else
      if (cp - a) % LOWER[base + 2] == 0 then
        return cp + LOWER[base + 3]
      end
      return cp
    end
  end
  return cp
end

-- Locale-independent full lower-casing (the same mapping as Python's str.lower).
function M.lower(s)
  if not s:find("[\128-\255]") then
    return s:lower()
  end
  local parts = {}
  for _, cp in ipairs(M.codepoints(s)) do
    local multi = LOWER_MULTI[cp]
    if multi then
      for _, m in ipairs(multi) do
        parts[#parts + 1] = char(m)
      end
    else
      parts[#parts + 1] = char(lower_cp(cp))
    end
  end
  return table.concat(parts)
end

-- UTF-16 code units of one code point.
function M.units(cp)
  return cp >= 0x10000 and 2 or 1
end

-- Length of s in UTF-16 code units (SPEC 8: lengths count UTF-16 code units).
function M.length(s)
  if not s:find("[\128-\255]") then
    return #s
  end
  local n = 0
  for _, cp in ipairs(M.codepoints(s)) do
    n = n + (cp >= 0x10000 and 2 or 1)
  end
  return n
end

-- Splits s on the single-byte separator sep, keeping empty fields (like Python's str.split).
function M.split(s, sep)
  local out, start = {}, 1
  while true do
    local at = s:find(sep, start, true)
    if not at then
      out[#out + 1] = s:sub(start)
      return out
    end
    out[#out + 1] = s:sub(start, at - 1)
    start = at + 1
  end
end

return M
