-- pet-core: shared pet behaviour (Lua 5.4 client). See SPEC.md at the repository root.
--
-- require("petcore") gives every public name in one table. Each part can also be required on
-- its own: petcore.model, petcore.rules, petcore.follow, petcore.commands, petcore.wire and
-- petcore.json (petcore.text and petcore.unicode are internal helpers).
--
-- Some hosts do not search ?/init.lua; require("petcore.init") works everywhere.

local M = { VERSION = "0.1.0" }

for _, name in ipairs({ "model", "rules", "follow", "commands", "wire" }) do
  for k, v in pairs(require("petcore." .. name)) do
    M[k] = v
  end
end
M.json = require("petcore.json")

return M
