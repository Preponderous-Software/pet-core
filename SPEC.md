# pet-core specification, version 0.1

This document is the source of truth for pet-core. It is language-neutral: every client (Java,
C#, Python, Lua, and later C) implements exactly these rules, and the conformance vectors in
`vectors/` (section 13) are the executable form of this text. If a client and this document
disagree, the client is wrong. If this document and a vector disagree, fix whichever one is
wrong and record the change in section 15.

The words MUST, SHOULD and MAY are used as in RFC 2119.

## 1. Scope

pet-core is the game-free part of a pets system: the pet record, its modes, mood and hunger,
taming and befriending, the follow controller, direct commands, ownership and access, naming,
the roster line sent to other players, and a versioned save format. A game supplies positions,
time, input and rendering, and acts on pet-core's decisions. pet-core never touches an engine,
a clock, a file or the network.

Every rule takes its tunable numbers from a rules object (`MoodRules`, `BondRules`,
`FollowRules`, `PressRules`, `SendRules`, `NameRules`, `AccessRules`). The defaults given here
are the reference values; vectors use the defaults unless a vector says otherwise.

Numbers are IEEE 754 doubles in every client. Times are seconds. Distances are metres (one
Minecraft block counts as one metre). Days are whole numbers on a clock the game chooses
(in-game days, real days); `-1` means "never".

## 2. The pet record

| Field | Type | Default | Meaning |
|---|---|---|---|
| `id` | id (2.1) | `""` | Unique within a save. Required. |
| `owner` | id | `""` | The owning player's id. Empty when the game keeps one save per player. |
| `name` | name (8) | `""` | Display name. Required. |
| `kind` | field (2.1) | `""` | Game-defined species or look key, e.g. `dog.mutt.tan`, `wolf`. |
| `mode` | mode (3) | `follow` | |
| `happiness` | number 0..`max` | `MoodRules.start` (70) | |
| `home` | id | `""` | Game-defined home id (a property code, a bed). Empty = no home. |
| `stay` | vec3 or absent | absent | Where a staying pet stays. |
| `fedDay` | day | -1 | Last day it had a treat. |
| `treatsDay`, `treatsToday` | day, int | -1, 0 | Treats given on `treatsDay`. |
| `petDay`, `petsToday` | day, int | -1, 0 | Pats given on `petDay`. |
| `adoptedDay` | day | 0 | Days before this never count against mood. |
| `locked` | bool | false | Section 9. |
| `trusted` | list of ids | `[]` | Players other than the owner with access. Never contains the owner. |
| `extra` | map string to string | `{}` | Game-specific fields pet-core stores and never reads. |

A **state** is a save's worth of pets: `treats` (the shared treat bag, 0..999, or `-1` for "no
bag, never runs out"), `lastDay` (the last day mood was advanced to, or -1) and the list of
pets in roster order.

### 2.1 Ids and fields

- `safe(s)` keeps letters (Unicode categories L*), decimal digits (Nd), `_` and `-`, and stops
  at 64 characters. Ids and homes are always passed through `safe`.
- `field(s)` keeps letters, digits, `.`, `-` and `_` (no length cap). Kinds use `field`.
- `newId(rng, taken)` is `"p"` followed by `rng.nextInt(0xFFFFFF)` as six lower-case hex
  digits, drawn again while the id is in `taken`. Games MAY use their own ids (entity UUIDs);
  pet-core only requires that they survive `safe` unchanged.

## 3. Modes

| Mode | Wire name | Wire char | Behaviour |
|---|---|---|---|
| Follow | `follow` | `f` | Walks after its owner (6.2). |
| Stay | `stay` | `s` | Holds its stay spot (6.3). |
| Wander | `wander` | `w` | Roams near where it was let loose (6.5). |
| Home | `home` | `h` | Potters about at its home (6.4). |

### 3.1 Parsing

`parseMode(text, fallback)` trims and lower-cases the text, then accepts `follow`,
`following`, `f`, `stay`, `staying`, `s`, `wander`, `wandering`, `w`, `home`, `h`. Anything
else (including null) gives `fallback`.

### 3.2 The hold cycle and the effective mode

- `nextHold(mode, hasHome)`: Follow to Stay; Stay to Home when the pet has a home, else to
  Follow; Home to Follow; Wander to Follow.
- `effective(mode, hasHome)`: Home without a home behaves as Stay. Every other mode is itself.

### 3.3 Orders

- `setMode(pet, mode, spot)`: Home without a home is refused (returns false, nothing changes).
  Otherwise the mode is set; Stay sets the stay spot to `spot`; every other mode clears it.
- `sendTo(pet, spot)` is `setMode(pet, Stay, spot)`. A "send" needs no field of its own.
- `ownedBy(pets, owner)` lists the ids of the owner's pets in roster order (Gather and "all
  follow" apply to these).

## 4. Mood and hunger

Reference `MoodRules`: `start` 70, `max` 100, `petGain` 3, `maxPetsPerDay` 5, `mealGain` 15,
`snackGain` 4, `maxTreatsPerDay` 3, `hungryDayLoss` 12, `maxCatchUpDays` 7, `sadBelow` 30.

- `clamp(h)`: NaN gives `start`; below 0 gives 0; above `max` gives `max`.
- `hungry(pet, today)`: `fedDay != today`. `sad(h)`: `h < sadBelow`.
- `pat(pet, today)`: if `petDay != today`, set `petDay = today` and `petsToday = 0`. Then
  `petsToday += 1`. If `petsToday > maxPetsPerDay` return 0. Otherwise add `petGain` (clamped)
  and return the gain actually made.
- `feed(state, pet, today)`: if `treatsDay != today`, set `treatsDay = today`,
  `treatsToday = 0`. If `treatsToday >= maxTreatsPerDay` return **full** (checked before the
  bag). If the bag is not `-1`: when it is 0 or less return **no_treats**, else take one. Then
  `treatsToday += 1`; the treat is a meal (`mealGain`) when `fedDay != today`, else a snack
  (`snackGain`); set `fedDay = today`, add the gain (clamped) and return **fed**.
- `wantsTreat(pet, today)`: `treatsDay != today` or `treatsToday < maxTreatsPerDay`.
- `advanceTo(state, today)`: if `today < 0` return 0 and change nothing. If `lastDay < 0` or
  `lastDay > today` (first run, or a clock that went backwards) set `lastDay = today` and return
  0. Otherwise `days = min(today - lastDay, maxCatchUpDays)`; for each ended day
  `e` from `today - days` to `today - 1`, every pet with `fedDay != e` and `adoptedDay <= e`
  loses `hungryDayLoss` (clamped). Set `lastDay = today`; return `days`.

Mood is cosmetic by design: pets never leave or sicken. A game MAY read `sad` for body language.

## 5. Taming and befriending

### 5.1 Taming by chance

`check(request)` returns the first failing check in this order:

1. `not_tameable`: the target is a player or not a creature.
2. `already_pet`.
3. `disabled`: taming is switched off for this kind.
4. `at_limit`: `petCount >= petLimit`.
5. `missing_items`: `itemsHeld < itemsRequired`.
6. otherwise `ok`.

`endsSession(check)` is true for every refusal except `disabled` (the player may try another
creature without starting over).

`attempt(chance, roll, cancelAfterFail)` with `roll` in [0, 1): tamed when
`succeeds(chance, roll)`; the taming items are consumed either way; the session ends when
tamed, or when not tamed and `cancelAfterFail` is set.

`succeeds(chance, roll)` is `roll < chance`, false when either is NaN. Chance 1 always
succeeds; chance 0 never does. Games draw `roll` from any source; tests pass it in.

### 5.2 Befriending by repeated feeding

Reference `BondRules`: `feedsNeeded` 3, `minGapSeconds` 6, `forgetSeconds` 600,
`chancePerFeed` 1, `farKeep` 4, `nearKeep` 1.5.

A bond keeps `feeds`, whether it has `started`, and the time of the last accepted treat.
`feed(now, roll)`:

1. If started and `now - last > forgetSeconds`: `feeds = 0`, not started (it forgot you).
2. If started and `now - last < minGapSeconds`: return **too_soon** (nothing changes).
3. Mark started, `last = now`.
4. If not `succeeds(chancePerFeed, roll)`: return **refused** (the treat was eaten, the bond did
   not grow, and the gap still applies).
5. `feeds += 1`; return **befriended** when `feeds >= feedsNeeded`, else **ate**.

`remembers(now)`: `feeds > 0` and `now - last <= forgetSeconds`. `trust(now)`: when it
remembers, `min(1, feeds / max(1, feedsNeeded))`, else 0. `keepAway(now)`:
`farKeep - (farKeep - nearKeep) * trust(now)`.

A one-roll tame (5.1) is the bond with `feedsNeeded = 1` and `chancePerFeed = chance`; games
pick whichever reads better.

## 6. The follow controller

One controller per pet, ticked by the game with an input and the seconds since the last tick
(`dt`; negative or NaN counts as 0). It returns a **decision**: an act (`hold`, `move`,
`teleport`), a pose (`stand`, `sit`, `lie`, `walk`, `run`), a target point, a speed and a
reason code (6.6). It keeps a little memory and draws from its own `PetRandom` (section 10)
seeded at construction.

### 6.1 Geometry

Y is up. *Flat distance* ignores Y. `flatNormalized(v)` is the unit ground-plane vector, or
zero when the ground length is below 1e-5. *Back* is minus the owner's flat-normalized forward,
or (0, 0, -1) when the forward has no ground length below 0.5. **Behind** the owner is
`owner + back * (max(minFollowDistance, followDistance) + 0.5)`; that is where a teleporting
pet appears, out of the owner's view.

Input: `mode`, `pet`, `owner`, `ownerForward`, `ownerSpeed`, `ownerInVehicle`, `hasHome`,
`home`, `hasStay`, `stay`, `followDistance`, `homeWhenAway`, `pathBroken`, `night`.

Reference `FollowRules`: `teleportDistance` 45, `brokenPathSeconds` 3, `catchUpDistance` 12,
`rejoinDistance` 15, `startSlack` 1.2, `stopSlack` 0.2, `sitAfter` 2.5, `lieAfter` 14,
`stillSpeed` 0.3, `runGap` 6, `ownerRunSpeed` 3.2, `walkSpeed` 1.8, `runSpeed` 5.5, `maxSpeed` 9,
`runSpeedFactor` 1.15, `minFollowDistance` 0.5, `brokenPathFollowFactor` 2.5, `wanderSpeed` 1.1,
`wanderRadius` 5, `roamRadius` 12, `homeTeleportDistance` 30, `stayReturnDistance` 1.5,
`stayTeleportDistance` 40, `stayRunDistance` 5, `stayLieAfter` 20, `arrived` 0.8, `idleMin` 4,
`idleSpread` 8, `napChanceDay` 0.3, `napChanceNight` 0.7, `napMin` 30, `napSpread` 40.

### 6.2 Each tick, and Follow

1. `clock += dt`. `ownerStill` grows by `dt` while `ownerSpeed < stillSpeed`, else resets to
   0. `pathBrokenFor` grows by `dt` while `pathBroken`, else resets to 0.
2. Take `mode = effective(mode, hasHome)`. Any mode but Wander forgets the roam anchor.
3. Any mode but Follow clears "away at home" and "owner was driving", then runs Home (6.4),
   Wander (6.5) or Stay (6.3).
4. Follow, owner in a vehicle: remember "owner was driving", stop moving. With `homeWhenAway`
   and a home, mark **away at home** and carry on to step 6; otherwise hold `sit` at the pet
   (`owner_in_vehicle`).
5. Follow, owner just left a vehicle: clear "was driving"; if not away at home and the flat
   distance is above `catchUpDistance`, teleport behind (`owner_left_vehicle`).
6. Away at home: if the owner is on foot within `rejoinDistance` (flat), clear it and follow;
   otherwise run Home (6.4).
7. Following, with `follow = max(minFollowDistance, followDistance)`:
   - full (3D) distance above `teleportDistance`: teleport behind (`too_far`);
   - `pathBrokenFor > brokenPathSeconds` and flat distance above
     `follow * brokenPathFollowFactor`: teleport behind (`no_path`);
   - start moving once flat distance exceeds `follow + startSlack`; stop once it is at most
     `follow + stopSlack` (the gap between the two stops start/stop chatter);
   - moving: run when flat distance exceeds `follow + runGap` or the owner is faster than
     `ownerRunSpeed`. Run speed is `min(maxSpeed, max(runSpeed, ownerSpeed * runSpeedFactor))`;
     walk speed is `max(walkSpeed, min(ownerSpeed, ownerRunSpeed))`. The target is `owner +
     side * follow` where `side` is the flat-normalized pet-minus-owner (or *back* when that
     has ground length below 0.5). Reasons `catching_up` / `following`;
   - not moving: hold at the pet, `lie` once `ownerStill > lieAfter`, `sit` once
     `ownerStill > sitAfter`, else `stand` (`by_owner`).

Every teleport stops moving and resets `pathBrokenFor` to 0.

### 6.3 Stay

The spot is `stay` when `hasStay`, else the pet's own position. With `d` the flat distance to
it: when `d > stayTeleportDistance`, or `pathBrokenFor > brokenPathSeconds` and
`d > 2 * stayReturnDistance`, teleport to the spot (`stay_teleport`). Else when
`d > stayReturnDistance`, move there, running at `runSpeed` when `d > stayRunDistance`
(`stay_run`) else walking at `walkSpeed` (`stay_walk`). Both reset the held time. Else add
`dt` to the held time and hold `sit`, or `lie` once it exceeds `stayLieAfter` (`staying`).

### 6.4 Home

With `d` the flat distance to `home`: when `d > homeTeleportDistance`, or
`pathBrokenFor > brokenPathSeconds` and `d > 2 * wanderRadius`, drop any wander and nap plan
and teleport home (`home_teleport`). Otherwise potter (6.5.1) round `home` within
`wanderRadius`.

### 6.5 Wander

On the first Wander tick (after any other mode) the pet's position becomes the roam anchor and
any wander plan is dropped. It then potters round the anchor within `roamRadius`. Wander never
teleports. A game whose engine has its own idle AI MAY ignore Wander's move decisions.

#### 6.5.1 Pottering

1. While `clock < napUntil`: hold `lie` (`napping`).
2. With a wander target: while flat distance to it exceeds `arrived` and `pathBrokenFor <
   brokenPathSeconds`, walk there at `wanderSpeed` (`wandering`). On arrival (or a broken path)
   drop the target, set `idleUntil = clock + idleMin + r1 * idleSpread`, then with
   `r2 < (night ? napChanceNight : napChanceDay)` set
   `napUntil = clock + napMin + r3 * napSpread`.
3. While `clock < idleUntil`: hold `sit` (`resting`).
4. Pick a target: angle `a = r4 * 2 * pi`, radius `rr = 1 + r5 * (radius - 1)`, target
   `centre + (cos(a) * rr, 0, sin(a) * rr)`; walk there (`wandering`).

`r1`..`r5` are successive `nextDouble()` draws, in that order, only when the step runs.

### 6.6 Reason codes

`owner_in_vehicle`, `owner_left_vehicle`, `too_far`, `no_path`, `catching_up`, `following`,
`by_owner`, `stay_teleport`, `stay_run`, `stay_walk`, `staying`, `home_teleport`, `napping`,
`wandering`, `resting`. They are for logs and tests; games MUST NOT show them to players.

### 6.7 Recall and away-at-home

`recall()` ("follow me") clears away-at-home and was-driving, drops the wander target and ends
any nap. `awayAtHome` is readable so a game can show "waiting at home".

## 7. Direct commands

### 7.1 Tap or hold on a pet

Reference `PressRules`: `holdSeconds` 0.5, `fillDelay` 0.12, `lookAwaySeconds` 0.25.

A press is started on a pet at time `now` (a new start replaces any press), then ticked with
`now`, `keyDown` and `onPet` (the player still looks at that pet):

1. No press: **none**.
2. `dt = max(0, now - last)`, `last = now`.
3. Already used: if the key is up, end the press. Return **none**.
4. Looking away accumulates (`away += dt`; looking back resets it to 0). If
   `away > lookAwaySeconds` the press is used (swallowed); end it if the key is up; **none**.
5. Key up: end the press; **tap** if held less than `holdSeconds`, else **none**.
6. Key down and held at least `holdSeconds`: mark used, **hold** (fires once).
7. Otherwise **pending**.

`fill(now)` for a radial ring: 0 with no press or a used one; else
`(now - start - fillDelay) / (holdSeconds - fillDelay)` clamped to 0..1.

A tap pats or feeds; a hold applies `nextHold` (3.2).

### 7.2 Send to a spot, and which pet is looked at

Reference `SendRules`: `range` 30, `groundNormalY` 0.6, `navSlack` 1.2, `navSlackY` 1.5,
`lookRadius` 0.6, `lookWiden` 0.01, `lookTie` 0.15, `spreadRadius` 0.9.

- `validate(eye, hit, hitPoint, normalY, sampled, navPoint)`: **no_spot** when nothing was hit
  (or the hit point has NaN); **too_far** when the 3D distance from the eye exceeds `range`;
  **not_ground** unless `normalY >= groundNormalY`; **no_path** when no walkable point was
  sampled, or it is more than `navSlack` away (flat) or `navSlackY` away (height) from the hit.
  On **ok** the target is the walkable point; otherwise it is the hit point.
- `pick(candidates, all)`: only pets in Follow with a non-empty id and a number distance,
  sorted nearest first by a **stable** sort (equal distances keep input order); the first one,
  or all of them.
- `spread(spot, index, count)`: the spot when `count <= 1` or `index < 0`; else
  `spot + (cos(a), 0, sin(a)) * spreadRadius` with `a = 2 * pi * index / count`.
- `lookedAt(eye, forward, points)`: -1 when `forward` is shorter than 1e-5. Each point's
  `along` is its distance along the unit forward and `off` its distance from the ray. Skip
  points with `along <= 0` or `along > range` or `off > lookRadius + along * lookWiden`. A point
  becomes best when `off < bestOff - lookTie`, or when `|off - bestOff| <= lookTie` and
  `along < bestAlong`. Returns the best index or -1.

### 7.3 Command catalogue

| Group | Commands | Who |
|---|---|---|
| interact | `view`, `pat`, `feed`, `mount` | anyone on an unlocked pet; owner and trusted on a locked one |
| order | `follow`, `stay`, `wander`, `home`, `call`, `gather`, `send`, `recall` | owner; trusted too when `AccessRules.trustedCanOrder` |
| manage | `rename`, `lock`, `unlock`, `trust`, `untrust`, `transfer`, `release` | owner only |

`call` (one pet) and `gather` (all of `ownedBy`) are game actions: teleport the pet(s) behind
the owner (6.1). `release` removes the pet from the state.

## 8. Naming

Reference `NameRules`: `maxLength` 16, `extraChars` `" '-"` (space, apostrophe, hyphen),
`reserved` `["cancel"]`, `defaultTemplate` `"{owner}'s pet"`.

- `sanitize(raw)`: keep letters (L*), decimal digits (Nd) and `extraChars`; trim spaces from
  both ends. Null gives `""`.
- `clean(raw)` (used when loading and decoding): sanitize; if longer than `maxLength`, cut to
  `maxLength` and trim spaces again.
- `validate(raw, taken)` (used when a player types a name): sanitize, then **empty**,
  **too_long** (longer than `maxLength`; never cut), **reserved**, **taken** (any of the owner's
  other pet names), else **ok**. Comparisons lower-case both sides (locale-independent). The
  sanitized name is returned with the result.
- `defaultName(ownerName)`: the template with `{owner}` replaced, then `clean`ed.
- `suggest(pool, count, seed, taken)`: the pool minus taken names (the whole pool if every
  name is taken), shuffled by Fisher-Yates from the last index down with
  `j = rng.nextInt(i + 1)` on a fresh `PetRandom(seed)`, first `count` kept.

Lengths count UTF-16 code units. Names SHOULD stay in the Basic Multilingual Plane.

## 9. Ownership and access

- The owner always has access and is never in `trusted`.
- `canInteract(pet, player)`: not locked, or the player is the owner, or trusted. An empty
  player id is never the owner or trusted.
- `authorize(command, pet, player)`: by group as in 7.3; refusals are **no_access**
  (interact) and **not_owner** (order, manage).
- `grant(pet, player)`: `safe` the id; no change (false) when empty, the owner, or already
  trusted; else append.
- `revoke(pet, player)`: remove; true when it was there.
- `transfer(pet, from, to, recipientCount, recipientLimit)`: **not_owner** unless `from` owns
  it; **same_owner** when `safe(to)` is empty or equals `from`; **recipient_at_limit** when
  `recipientCount >= recipientLimit`; else the owner becomes `to`, `to` leaves `trusted`, the
  old owner is not added, **ok**.

## 10. The shared random source

Every rule that needs randomness and has vectors uses `PetRandom`, mulberry32 on an unsigned
32-bit state initialised to the seed (two's-complement for negative seeds). All arithmetic is
modulo 2^32:

```
state = state + 0x6D2B79F5
t = state
t = (t xor (t >> 15)) * (t or 1)
t = t xor (t + (t xor (t >> 7)) * (t or 61))
return t xor (t >> 14)            -- nextUInt
nextDouble = nextUInt / 2^32      -- in [0, 1)
nextInt(n) = floor(nextDouble * n), or 0 when n <= 0
```

`hash3(a, b, c)` is stateless, for "one roll per day" choices that must not change on reload:
`h = 2166136261`; for each of a, b, c: `h = (h xor x) * 16777619`; then `h ^= h >> 15`,
`h *= 2246822519`, `h ^= h >> 13`; return `(h and 0xFFFFFF) / 2^24`.

## 11. The roster line

One line a player sends so other players can show their pets:

```
HEADER|owner|pet;pet;...
pet = id,kind,mode,name,home,happiness,stay
```

- `HEADER` is chosen by the game (default `PC1`) so an existing protocol keeps its header.
- `mode` is the wire char (3). `happiness` is rounded half to even to a whole number. `stay` is
  `x:y:z` with one decimal each, or `-`.
- One decimal is `k = floor(|v| * 10 + 0.5)` computed in doubles, printed as `k / 10`, `.`,
  `k % 10`, with `-` in front only when `v < 0` and `k != 0`. (So 1.25 gives `1.3`, -0.04 gives
  `0.0`.)
- Encoding passes `id`, `home` and `owner` through `safe`, `kind` through `field` and `name`
  through `clean`, so no field can contain `|`, `;`, `,` or `:`. At most `maxPets` (default 4)
  pets are written.

Decoding is strict about the line and lenient about pets:

- Reject (not a roster) when the line is empty, longer than 1024 characters, does not split
  into exactly three parts on `|`, has a different header, or `safe(owner)` is empty.
- An empty pet part is a roster with no pets.
- Split pets on `;`; stop at `maxPets` decoded pets. A pet with fewer than 7 fields is skipped;
  extra fields (a newer writer) are ignored. Clean each field as when encoding; unknown mode
  chars read as Follow; skip pets whose id or name comes out empty.
- Happiness is read only when it is an optional sign plus ASCII digits that fit 32 bits, then
  clamped; otherwise it is `start`.
- Each stay coordinate MUST match `[+-]?(digits[.digits*] | .digits)([eE][+-]?digits)?` and be
  finite with magnitude below 100000; otherwise the pet has no stay spot.
- Decoded pets take the line's owner.

New fields MUST NOT be added to a pet without a header change: older decoders read only seven.

## 12. The save format

### 12.1 Writing

```json
{"format": "pet-core", "version": 1, "treats": 0, "lastDay": -1,
 "pets": [{"id": "...", "owner": "...", "name": "...", "kind": "...", "mode": "follow",
           "happiness": 70, "home": "", "stay": [x, y, z], "fedDay": -1, "treatsDay": -1,
           "treatsToday": 0, "petDay": -1, "petsToday": 0, "adoptedDay": 0, "locked": false,
           "trusted": [], "extra": {}}]}
```

`stay` is omitted when the pet has none. Writers always write the current version. Key order
and number formatting are not significant; readers compare values.

### 12.2 Reading

1. Parse JSON; the root MUST be an object.
2. `format`, if present and not null, MUST be `"pet-core"`.
3. `version` MUST be a number that rounds (half to even) to 1 or more, and not above the
   current version.
4. Integers are numbers rounded half to even; anything that is not a number gives the default.
5. `treats` is clamped to -1..999; `lastDay` to at least -1.
6. `pets` that is not a list gives no pets. For each entry, until `maxPets` (default 64) pets
   are kept: skip non-objects; clean every field as in 2.1 and 8; `mode` via `parseMode` with
   the reader's fallback (default Follow); `happiness` clamped (default `start`); `fedDay`,
   `treatsDay`, `petDay` at least -1; `treatsToday` 0..`maxTreatsPerDay`; `petsToday` 0..1000;
   `adoptedDay` at least 0; `locked` true only for JSON `true`; `stay` only when an array of
   three finite numbers each below 100000 in magnitude; `trusted` keeps strings, `safe`d,
   non-empty, unique and not the owner; `extra` keeps string values only. Skip pets whose id or
   name comes out empty, and later pets with an id already kept. Skipped pets do not count
   toward `maxPets`.
7. Unknown fields are ignored (a newer minor writer may add them).

### 12.3 Versioning

`version` is bumped only for changes an older reader would get wrong. A reader MUST refuse a
newer version rather than guess (and the game MUST NOT overwrite that file). Migrations from
version N to N+1 are pure functions on the parsed JSON, applied in order before step 4.
Additive optional fields do not bump the version.

### 12.4 Errors

`not_json`, `not_object`, `wrong_format`, `no_version`, `too_new`.

### 12.5 Game save files

A game MAY keep its own save format and convert to and from the pet record at the edges
(section 14). pet-core's format exists so new games need not invent one.

## 13. Conformance vectors

`vectors/*.json` hold one suite each: `{"suite", "spec", "cases": [...]}`. Every case has a
`name` and an `op`; the rest of its fields are the op's inputs and an `expect`.

Comparison rules for every client:

- An expected object is a **subset**: only its keys are checked. A key whose expected value is
  `null` MUST be absent or null.
- Arrays are compared element by element and MUST have the same length.
- Numbers match within 1e-6.
- Enum results are lower snake case (`not_tameable`, `too_soon`, `no_path`).
- The string `"NaN"` stands for a NaN input.
- Pets and states in inputs are written in the save format (12) and are loaded through the
  reader before use; `check` steps compare against the writer's output.
- Steps with `repeat: n` tick n times and check every tick.
- `targetWithin: {centre, min, max}` checks the decision's flat distance from `centre`.

Most expectations were worked out by hand from this document. Those that depend on the random
source (wander targets in two follow sequences, name suggestions, new ids, the random suite
itself) were computed with one client and confirmed by every other; the mulberry32 output for
seed 42 matches the published reference value. `tools/build_vectors.py` regenerates the files.

| Suite | Section | Cases |
|---|---|---|
| random | 10 | 10 |
| modes | 3 | 35 |
| mood | 4 | 25 |
| taming | 5 | 27 |
| follow | 6 | 38 |
| commands | 7 | 41 |
| access | 9 | 37 |
| naming | 8 | 37 |
| ids | 2.1 | 14 |
| roster | 11 | 41 |
| save | 12 | 28 |
| **total** | | **333** |

A client conforms when it passes every case.

## 14. What stays in the game

pet-core deliberately leaves these to each game:

- **Rendering and animation**: models, gaits, tail wag, poses' look, name tags.
- **Engines**: navmesh or pathfinding, entity AI, physics, raycasts (pet-core takes their
  results: `pathBroken`, the send ray's hit, the walkable point).
- **Catalogues**: which species and looks exist, which items tame which kind, default chances,
  name pools. pet-core takes a `kind` string and numbers.
- **Spawning**: when and where a wild creature appears (a game may use `hash3`).
- **Lineage and breeding**: parents and children live in `extra` if a game wants them.
- **Damage rules**: protecting pets from damage, or others from pets.
- **Persistence I/O**: file paths, atomic writes, per-player or per-world files.
- **UI**: chat commands, menus, prompts and their wording.
- **Networking**: how the roster line travels between players.
- **Homes**: what a home id means and where it is (pet-core takes a position).
- **Selection**: "the selected pet" in chat-command UIs.

## 15. Changes

- 0.1 (2026-11-28): first version. Rules taken from two existing pets systems, a Minecraft
  plugin (taming by chance, lock and access list, rename limits, modes Follow / Stay / Wander)
  and a Unity mod (mood and treats, befriending, the follow controller, hold and send
  commands, roster line, home mode).
- 0.2 (2026-12-05): no rule changes. A Lua 5.4 client (clients/lua) joins Java, C# and Python and
  passes every vector.
