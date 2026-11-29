# Parity sketch: Wild Pets (Minecraft plugin, Java)

[Wild Pets](https://github.com/Dans-Plugins/Wild-Pets) lets players tame almost any mob. This
note maps its current code onto pet-core and sketches an adapter. **Nothing in Wild Pets has
been changed**; this is a plan.

## What maps directly

| Wild Pets today | pet-core | Notes |
|---|---|---|
| `Pet.uniqueID` (entity UUID) | `PetRecord.id` | A UUID survives `Ids.safe` (letters, digits, `-`). |
| `Pet.ownerUUID` | `owner` | |
| `Pet.name` | `name` | See naming below. |
| entity type (`EntityConfig.type`) | `kind` | e.g. `wolf`, `horse` (lower case). |
| `movementState` `Wandering` / `Following` / `Staying` | `mode` `wander` / `follow` / `stay` | `PetMode.parse` already accepts the `-ing` forms, so old saves read as is. Wild Pets has no Home; it can adopt it later. |
| `lastKnownLocation` | `extra["lastKnown"]` | Or `stay` when staying. |
| `locked` | `locked` | |
| `accessList` (contains the owner) | `trusted` (never contains the owner) | Adapter: `trusted = accessList - owner`; writing back, `accessList = trusted + owner`. |
| `parentIDs`, `childIDs` | `extra["parents"]`, `extra["children"]` | Lineage stays game-specific (SPEC 14). |
| `assignedID` | `extra["assignedID"]` | Only used by `/wp select` by number. |
| `PetList` (per owner) | `PetState.pets` filtered by `owner` | `PetState.countOwnedBy(owner)`, `names(owner)`. |
| `petLimit` config | `Taming.Request.petLimit`, transfer's `recipientLimit` | |
| `EntityConfig.chanceToSucceed`, `requiredTamingItem`, `tamingItemAmount`, `enabled` | `Taming.Request` + `Taming.attempt` | The item *type* check stays in the plugin; it passes `itemsHeld` (0 when the wrong item). |
| `cancelTamingAfterFailedAttempt` | `attempt(..., cancelAfterFail)` | |
| `InteractionHandler.rollDice` (`random > 1 - chance`) | `Taming.succeeds(chance, roll)` (`roll < chance`) | Same odds; the roll is passed in, so it is testable. |
| lock / unlock (owner only) | `Access.authorize(LOCK/UNLOCK, ...)` | |
| right-click and mount of a locked pet (owner or access list) | `Access.authorize(VIEW/MOUNT, ...)` | |
| `/wp trade` + `PetListRepository.transferPet` | `Access.transfer` | Same checks: owner only, not yourself, recipient under the limit; old owner leaves access. |
| `/wp rename` checks (taken, `cancel`, `petNameCharacterLimit`) | `Naming.validate` | Use rules `maxLength = petNameCharacterLimit` (20), `extraChars = "'_-"`. |
| default name `<player>'s_Pet` | `Naming.defaultName` with template `{owner}'s_Pet` | |
| `/wp follow`, `/wp stay`, `/wp wander` | `Access.setMode` | `setMode(STAY, entityLocation)` records the spot. |
| `/wp call`, `/wp gather` | `Access.Command.CALL/GATHER` + `FollowController.behindOf` | |
| `MoveHandler` (teleport following pets on chunk change) | `FollowController` with Minecraft-sized `FollowRules` | e.g. `teleportDistance = 16`, `followDistance = 3`. |
| `Pet.applyAIState` (`setAware(!staying)`) | decision `act` | Stay holds; Wander can keep vanilla AI (SPEC 6.5 allows ignoring Wander moves). |
| `pets.json` (list of string maps) | `SaveFormat` | Keep reading the old file once; write pet-core's from then on (see migration). |

## What stays in the plugin

Bukkit events and commands, entity lookup by UUID, `setPersistent` / `setRemoveWhenFarAway`,
custom names over heads, damage protection (`damageToPetsEnabled`, `damageFromPetsEnabled`),
breeding (`bornPetsEnabled`), the entity config table, bStats, chat formatting, the
right-click cooldown and the "selecting / locking / taming" chat sessions.

## Small differences to decide on

- A player clicked while taming: Wild Pets keeps the taming session; pet-core's `not_tameable`
  ends it. Either accept the change or have the adapter ignore `endsSession` for players.
- Wild Pets accepts any characters in names; pet-core filters to letters, digits and the extra
  characters. Names with colour codes or symbols would be cleaned on first load.
- Wild Pets' access list includes the owner; pet-core's `trusted` does not (adapter above).

## Adapter sketch

```java
// pets: the plugin's PetState; one FollowController per loaded pet entity
FollowRules mc = new FollowRules();
mc.teleportDistance = 16;   // about a chunk
mc.walkSpeed = 1.0;         // mob speeds are attributes; scale in the adapter

void onTick(Player owner, Mob mob, PetRecord pet, FollowController brain) {
    FollowController.Input in = new FollowController.Input();
    in.mode = pet.mode;
    in.pet = vec(mob.getLocation());
    in.owner = vec(owner.getLocation());
    in.ownerForward = vec(owner.getLocation().getDirection());
    in.ownerSpeed = owner.getVelocity().length() * 20;      // blocks per tick -> per second
    in.ownerInVehicle = owner.isInsideVehicle();
    in.hasStay = pet.stay != null;
    in.stay = pet.stay == null ? Vec3.ZERO : pet.stay;
    in.followDistance = 3;
    in.pathBroken = !mob.getPathfinder().hasPath();
    FollowController.Decision d = brain.tick(in, 0.05 * interval);
    switch (d.act) {
        case TELEPORT: mob.teleport(loc(d.target)); break;
        case MOVE: mob.getPathfinder().moveTo(loc(d.target), d.speed / 4.3); break;
        case HOLD: mob.getPathfinder().stopPathfinding(); break;
    }
}

// taming
Taming.Request q = new Taming.Request();
q.tameable = entity instanceof LivingEntity && !(entity instanceof Player);
q.alreadyPet = repo.getPet(entity) != null;
q.enabled = config.isEnabled();
q.petCount = state.countOwnedBy(uuid);
q.petLimit = configService.getInt("petLimit");
q.itemsHeld = hand.getType() == config.getRequiredTamingItem() ? hand.getAmount() : 0;
q.itemsRequired = config.getTamingItemAmount();
Taming.Check check = Taming.check(q);
if (check == Taming.Check.OK) {
    Taming.Outcome o = Taming.attempt(config.getChanceToSucceed(), random.nextDouble(), cancelAfterFail);
    ...
}
```

Distribution: vendor pet-core's Java sources or depend on the JitPack artifact
(`com.github.Preponderous-Software:pet-core`) and shade it; pet-core has no dependencies.

## Migration steps (later)

1. Add pet-core as a shaded dependency; no behaviour change.
2. Route taming, rename, lock, access and trade checks through pet-core; keep messages.
3. Add a one-time importer: read `pets.json`, build `PetRecord`s (mapping above), write
   `pets-core.json` with `SaveFormat`, keep the old file as a backup. Never delete it.
4. Replace `MoveHandler` with a per-pet `FollowController` tick on a scheduler (every 4 to 10
   ticks), behind a config switch defaulting to the old behaviour for one release.
5. Optional: Home mode (a bed or a claimed block as `home`), mood and treats.
