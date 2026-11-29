"""Pet record, state, modes, the shared random source, ids and naming (SPEC sections 2, 3, 8, 10)."""

import math
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence


@dataclass(frozen=True)
class Vec3:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def __add__(self, o):
        return Vec3(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o):
        return Vec3(self.x - o.x, self.y - o.y, self.z - o.z)

    def scale(self, k):
        return Vec3(self.x * k, self.y * k, self.z * k)

    @property
    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    @property
    def flat_length(self):
        return math.sqrt(self.x * self.x + self.z * self.z)

    def flat_normalized(self):
        n = self.flat_length
        return ZERO if n < 1e-5 else Vec3(self.x / n, 0.0, self.z / n)

    def is_finite(self, limit):
        return all(_finite(v, limit) for v in (self.x, self.y, self.z))


ZERO = Vec3()


def distance(a, b):
    return (a - b).length


def flat_distance(a, b):
    return (a - b).flat_length


def _finite(v, limit):
    return not (math.isnan(v) or math.isinf(v)) and abs(v) < limit


class PetMode(Enum):
    FOLLOW = "follow"
    STAY = "stay"
    WANDER = "wander"
    HOME = "home"


_MODE_WORDS = {
    "follow": PetMode.FOLLOW, "following": PetMode.FOLLOW, "f": PetMode.FOLLOW,
    "stay": PetMode.STAY, "staying": PetMode.STAY, "s": PetMode.STAY,
    "wander": PetMode.WANDER, "wandering": PetMode.WANDER, "w": PetMode.WANDER,
    "home": PetMode.HOME, "h": PetMode.HOME,
}


def parse_mode(text, fallback):
    return _MODE_WORDS.get((text or "").strip().lower(), fallback)


def mode_char(mode):
    return mode.value[0]


def next_hold_mode(mode, has_home):
    if mode == PetMode.FOLLOW:
        return PetMode.STAY
    if mode == PetMode.STAY:
        return PetMode.HOME if has_home else PetMode.FOLLOW
    return PetMode.FOLLOW


def effective_mode(mode, has_home):
    return PetMode.STAY if mode == PetMode.HOME and not has_home else mode


@dataclass
class MoodRules:
    start: float = 70.0
    max: float = 100.0
    pet_gain: float = 3.0
    max_pets_per_day: int = 5
    meal_gain: float = 15.0
    snack_gain: float = 4.0
    max_treats_per_day: int = 3
    hungry_day_loss: float = 12.0
    max_catch_up_days: int = 7
    sad_below: float = 30.0


DEFAULT_MOOD = MoodRules()


@dataclass
class PetRecord:
    id: str = ""
    owner: str = ""
    name: str = ""
    kind: str = ""
    mode: PetMode = PetMode.FOLLOW
    happiness: float = 70.0
    home: str = ""
    stay: Optional[Vec3] = None
    fed_day: int = -1
    treats_day: int = -1
    treats_today: int = 0
    pet_day: int = -1
    pets_today: int = 0
    adopted_day: int = 0
    locked: bool = False
    trusted: List[str] = field(default_factory=list)
    extra: Dict[str, str] = field(default_factory=dict)

    @property
    def has_home(self):
        return bool(self.home)


UNLIMITED_TREATS = -1
MAX_TREATS = 999
CURRENT_VERSION = 1


@dataclass
class PetState:
    treats: int = 0
    last_day: int = -1
    pets: List[PetRecord] = field(default_factory=list)

    def get(self, pet_id):
        for p in self.pets:
            if p.id == pet_id:
                return p
        return None

    def names(self, owner=None):
        return [p.name for p in self.pets if owner is None or p.owner == owner]

    def count_owned_by(self, owner):
        return sum(1 for p in self.pets if p.owner == owner)


class PetRandom:
    """mulberry32 on a 32-bit state: the same numbers for a seed in every client (SPEC 10)."""

    def __init__(self, seed):
        self._state = seed & 0xFFFFFFFF

    def next_uint(self):
        self._state = (self._state + 0x6D2B79F5) & 0xFFFFFFFF
        t = self._state
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return (t ^ (t >> 14)) & 0xFFFFFFFF

    def next_double(self):
        return self.next_uint() / 4294967296.0

    def next_int(self, n):
        return 0 if n <= 0 else int(self.next_double() * n)

    @staticmethod
    def hash3(a, b, c):
        h = 2166136261
        for v in (a, b, c):
            h = ((h ^ (v & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
        h ^= h >> 15
        h = (h * 2246822519) & 0xFFFFFFFF
        h ^= h >> 13
        return (h & 0xFFFFFF) / float(0x1000000)


def _letter_or_digit(c):
    cat = unicodedata.category(c)
    return cat[0] == "L" or cat == "Nd"


ID_MAX_LENGTH = 64


def safe_id(s):
    out = []
    for c in s or "":
        if len(out) >= ID_MAX_LENGTH:
            break
        if _letter_or_digit(c) or c in "_-":
            out.append(c)
    return "".join(out)


def field_text(s):
    return "".join(c for c in (s or "") if _letter_or_digit(c) or c in ".-_")


def new_id(rng, taken):
    while True:
        pid = "p%06x" % rng.next_int(0xFFFFFF)
        if not taken or pid not in taken:
            return pid


@dataclass
class NameRules:
    max_length: int = 16
    extra_chars: str = " '-"
    reserved: Sequence[str] = ("cancel",)
    default_template: str = "{owner}'s pet"


DEFAULT_NAMES = NameRules()


def sanitize_name(raw, rules=DEFAULT_NAMES):
    if not raw:
        return ""
    return "".join(c for c in raw if _letter_or_digit(c) or c in rules.extra_chars).strip(" ")


def clean_name(raw, rules=DEFAULT_NAMES):
    s = sanitize_name(raw, rules)
    if len(s) > rules.max_length:
        s = s[: rules.max_length].strip(" ")
    return s


def same_name(a, b):
    return (a or "").lower() == (b or "").lower()


def validate_name(raw, taken, rules=DEFAULT_NAMES):
    """Returns (result, cleaned) where result is ok, empty, too_long, reserved or taken."""
    name = sanitize_name(raw, rules)
    if not name:
        return "empty", name
    if len(name) > rules.max_length:
        return "too_long", name
    if any(same_name(r, name) for r in rules.reserved):
        return "reserved", name
    if taken and any(same_name(t, name) for t in taken):
        return "taken", name
    return "ok", name


def default_name(owner_name, rules=DEFAULT_NAMES):
    return clean_name(rules.default_template.replace("{owner}", owner_name or ""), rules)


def suggest_names(pool, count, seed, taken):
    free = [n for n in pool if not (taken and any(same_name(t, n) for t in taken))]
    if not free:
        free = list(pool)
    rng = PetRandom(seed)
    for i in range(len(free) - 1, 0, -1):
        j = rng.next_int(i + 1)
        free[i], free[j] = free[j], free[i]
    return free[: max(0, count)]
