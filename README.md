# pet-core

Shared pet behaviour for games: one language-neutral spec, conformance test vectors, and
client libraries in Java, C#, Python and Lua that all pass them.

pet-core holds the game-free half of a pets system: the pet record, modes (follow, stay,
wander, home), mood and hunger, taming and befriending, a follow controller (keep-up distances,
running, teleporting when far, getting unstuck), direct commands (tap or hold on a pet, send a
pet to a spot), ownership and access (owner, locked, trusted players), naming rules, a one-line
roster for multiplayer, and a versioned save format. The game keeps rendering, pathfinding,
input and files, and acts on pet-core's decisions.

```mermaid
flowchart LR
    SPEC["SPEC.md (the rules)"] --> VEC["vectors/*.json (333 cases)"]
    VEC --> JAVA["Java client (Java 8, no deps)"]
    VEC --> CS["C# client (netstandard2.0 and 2.1)"]
    VEC --> PY["Python client (3.8+)"]
    VEC --> LUA["Lua client (5.4, no deps)"]
    JAVA --> MC["Minecraft plugins (Wild Pets)"]
    CS --> UNITY["Unity mods"]
    PY --> STRATA["Strata engine games"]
    LUA --> UE["UE4SS Lua mods"]
```

Each frame, a game asks the follow controller what a pet should do:

```mermaid
flowchart TD
    IN["game input: positions, owner speed, vehicle, path state, dt"] --> FC["FollowController.tick"]
    FC --> M{"effective mode"}
    M -->|follow| F["keep up, run, or teleport behind the owner"]
    M -->|stay| S["hold the spot, walk or run back"]
    M -->|home| H["potter, rest and nap near home"]
    M -->|wander| W["roam near where it was let loose"]
    F --> D["decision: hold, move or teleport, with pose, target, speed"]
    S --> D
    H --> D
    W --> D
    D --> OUT["game moves the entity and plays the pose"]
```

## Layout

| Path | What |
|---|---|
| `SPEC.md` | The rules, with every number. Start here. |
| `vectors/` | Conformance vectors: inputs and expected outputs for every rule. |
| `tools/build_vectors.py` | Regenerates `vectors/`. |
| `clients/java/` | Maven project, package `preponderous.petcore`. |
| `clients/csharp/PetCore/` | C# sources and a DLL project; `PetCore.Source.props` for source linking. |
| `clients/csharp/PetCore.Tests/` | C# vector runner (no NuGet needed). |
| `clients/python/pet_core/` | Python package; `tests/test_vectors.py` runs the vectors. |
| `clients/lua/petcore/` | Lua 5.4 modules; `tests/run_vectors.lua` runs the vectors. |
| `docs/parity/` | How Wild Pets maps onto pet-core, and how to move it. |

## Running the tests

```sh
# Java (JDK 8+ to run, any newer JDK builds Java 8 bytecode)
cd clients/java && mvn test

# C#
cd clients/csharp/PetCore.Tests && dotnet run -c Release

# Python
python3 clients/python/tests/test_vectors.py      # or: python3 -m pytest clients/python/tests

# Lua (5.4)
lua clients/lua/tests/run_vectors.lua
```

Each prints or reports 333 passing cases.

## Using it

**Java** (Java 8 bytecode; building needs JDK 9 or later): depend on it through
[JitPack](https://jitpack.io/#Preponderous-Software/pet-core) and shade it with a relocation,
or copy `clients/java/src/main/java/preponderous/petcore/` into the plugin.

```xml
<repositories>
  <repository><id>jitpack.io</id><url>https://jitpack.io</url></repository>
</repositories>
<dependency>
  <groupId>com.github.Preponderous-Software</groupId>
  <artifactId>pet-core</artifactId>
  <version>0.1.0</version>
</dependency>
```

No Bukkit types are involved; the plugin adapts its entities to `Vec3`, `PetRecord` and `FollowController.Input`.

**C#**: reference the `PetCore` DLL, or compile the sources into a mod so every type stays
internal to it:

```xml
<PropertyGroup>
  <ModPetCoreDir Condition="'$(ModPetCoreDir)' == ''">$(MSBuildThisFileDirectory)..\..\..\pet-core\clients\csharp</ModPetCoreDir>
</PropertyGroup>
<Import Project="$(ModPetCoreDir)\PetCore.Source.props" />
```

No Unity reference is needed; vectors are plain doubles.

**Python**: put `clients/python` on the path and `import pet_core`.

```python
import pet_core as pc

brain = pc.FollowController(seed=1)
d = brain.tick(pc.FollowInput(owner=pc.Vec3(5, 0, 0), owner_speed=1.5, follow_distance=2), dt=0.1)
print(d.act, d.pose, d.target, d.speed)   # move walk Vec3(x=3.0, y=0.0, z=0.0) 1.8
```

**Lua** (5.4, pure Lua, no dependencies): copy `clients/lua/petcore/` into the folder the host
loads modules from (for a UE4SS Lua mod, its `Scripts` folder) and `require("petcore.init")`.
See [`clients/lua/README.md`](clients/lua/README.md).

```lua
local pc = require("petcore.init")

local brain = pc.FollowController.new(1)
local d = brain:tick(pc.FollowInput.new{ owner = pc.Vec3.new(5, 0, 0), owner_speed = 1.5, follow_distance = 2 }, 0.1)
print(d.act, d.pose, d.target, d.speed)   -- move walk Vec3(3.0, 0.0, 0.0) 1.8
```

## Adding a client

Implement SPEC.md, write a runner for `vectors/` following the comparison rules in SPEC
section 13, and make every case pass. Use the spec's `PetRandom` (mulberry32), never the
platform's random, for anything with vectors.

## Licence

MIT. See `LICENSE`.
