"""Mood, taming and befriending, access and orders (SPEC sections 3.3, 4, 5, 9)."""

import math
from dataclasses import dataclass

from .model import DEFAULT_MOOD, UNLIMITED_TREATS, PetMode, safe_id

# ---------------------------------------------------------------- mood


def clamp_mood(h, r=DEFAULT_MOOD):
    if math.isnan(h):
        return r.start
    return 0.0 if h < 0 else r.max if h > r.max else h


def hungry(p, today):
    return p.fed_day != today


def sad(happiness, r=DEFAULT_MOOD):
    return happiness < r.sad_below


def advance_to(state, today, r=DEFAULT_MOOD):
    if today < 0:
        return 0
    if state.last_day < 0 or state.last_day > today:
        state.last_day = today
        return 0
    days = min(today - state.last_day, r.max_catch_up_days)
    for d in range(days):
        ended = today - days + d
        for p in state.pets:
            if p.fed_day != ended and p.adopted_day <= ended:
                p.happiness = clamp_mood(p.happiness - r.hungry_day_loss, r)
    state.last_day = today
    return days


def pat(p, today, r=DEFAULT_MOOD):
    if p.pet_day != today:
        p.pet_day = today
        p.pets_today = 0
    p.pets_today += 1
    if p.pets_today > r.max_pets_per_day:
        return 0.0
    before = p.happiness
    p.happiness = clamp_mood(p.happiness + r.pet_gain, r)
    return p.happiness - before


def feed(state, p, today, r=DEFAULT_MOOD):
    """Returns fed, full or no_treats."""
    if p.treats_day != today:
        p.treats_day = today
        p.treats_today = 0
    if p.treats_today >= r.max_treats_per_day:
        return "full"
    if state.treats != UNLIMITED_TREATS:
        if state.treats <= 0:
            return "no_treats"
        state.treats -= 1
    p.treats_today += 1
    meal = p.fed_day != today
    p.fed_day = today
    p.happiness = clamp_mood(p.happiness + (r.meal_gain if meal else r.snack_gain), r)
    return "fed"


def wants_treat(p, today, r=DEFAULT_MOOD):
    return p.treats_day != today or p.treats_today < r.max_treats_per_day


# ---------------------------------------------------------------- taming


def odds_succeeds(chance, roll):
    return not math.isnan(chance) and not math.isnan(roll) and roll < chance


def tame_check(tameable, already_pet, enabled, pet_count, pet_limit, items_held, items_required):
    if not tameable:
        return "not_tameable"
    if already_pet:
        return "already_pet"
    if not enabled:
        return "disabled"
    if pet_count >= pet_limit:
        return "at_limit"
    if items_held < items_required:
        return "missing_items"
    return "ok"


def tame_ends_session(check):
    return check not in ("ok", "disabled")


def tame_attempt(chance, roll, cancel_after_fail):
    ok = odds_succeeds(chance, roll)
    return {"tamed": ok, "itemsConsumed": True, "endSession": ok or cancel_after_fail}


@dataclass
class BondRules:
    feeds_needed: int = 3
    min_gap_seconds: float = 6.0
    forget_seconds: float = 600.0
    chance_per_feed: float = 1.0
    far_keep: float = 4.0
    near_keep: float = 1.5


class Bond:
    def __init__(self, rules=None):
        self._r = rules or BondRules()
        self._started = False
        self._last = 0.0
        self.feeds = 0

    def feed(self, now, roll=0.0):
        """Returns ate, too_soon, refused or befriended."""
        if self._started and now - self._last > self._r.forget_seconds:
            self.feeds = 0
            self._started = False
        if self._started and now - self._last < self._r.min_gap_seconds:
            return "too_soon"
        self._started = True
        self._last = now
        if not odds_succeeds(self._r.chance_per_feed, roll):
            return "refused"
        self.feeds += 1
        return "befriended" if self.feeds >= self._r.feeds_needed else "ate"

    def remembers(self, now):
        return self.feeds > 0 and now - self._last <= self._r.forget_seconds

    def trust(self, now):
        return min(1.0, self.feeds / float(max(1, self._r.feeds_needed))) if self.remembers(now) else 0.0

    def keep_away(self, now):
        return self._r.far_keep - (self._r.far_keep - self._r.near_keep) * self.trust(now)


# ---------------------------------------------------------------- access

INTERACT = ("view", "pat", "feed", "mount")
ORDER = ("follow", "stay", "wander", "home", "call", "gather", "send", "recall")
MANAGE = ("rename", "lock", "unlock", "trust", "untrust", "transfer", "release")


def command_group(cmd):
    if cmd in INTERACT:
        return "interact"
    if cmd in ORDER:
        return "order"
    if cmd in MANAGE:
        return "manage"
    raise ValueError("unknown command " + cmd)


def is_owner(p, player):
    return bool(player) and p.owner == player


def is_trusted(p, player):
    return bool(player) and player in p.trusted


def can_interact(p, player):
    return not p.locked or is_owner(p, player) or is_trusted(p, player)


def authorize(cmd, p, player, trusted_can_order=False):
    g = command_group(cmd)
    if g == "interact":
        return "ok" if can_interact(p, player) else "no_access"
    if g == "order":
        if is_owner(p, player):
            return "ok"
        return "ok" if trusted_can_order and is_trusted(p, player) else "not_owner"
    return "ok" if is_owner(p, player) else "not_owner"


def grant(p, player):
    player = safe_id(player)
    if not player or player == p.owner or player in p.trusted:
        return False
    p.trusted.append(player)
    return True


def revoke(p, player):
    if player in p.trusted:
        p.trusted.remove(player)
        return True
    return False


def transfer(p, from_player, to_player, recipient_count, recipient_limit):
    if not is_owner(p, from_player):
        return "not_owner"
    to_player = safe_id(to_player)
    if not to_player or to_player == from_player:
        return "same_owner"
    if recipient_count >= recipient_limit:
        return "recipient_at_limit"
    p.owner = to_player
    if to_player in p.trusted:
        p.trusted.remove(to_player)
    return "ok"


def set_mode(p, mode, spot):
    if mode == PetMode.HOME and not p.has_home:
        return False
    p.mode = mode
    p.stay = spot if mode == PetMode.STAY else None
    return True


def send_to(p, spot):
    set_mode(p, PetMode.STAY, spot)


def owned_by(pets, owner):
    return [p.id for p in pets if p.owner == owner]

