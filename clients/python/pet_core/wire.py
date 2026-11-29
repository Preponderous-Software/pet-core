"""Roster line and save file (SPEC sections 11 and 12)."""

import json
import math
import re

from .model import (CURRENT_VERSION, DEFAULT_MOOD, DEFAULT_NAMES, MAX_TREATS, UNLIMITED_TREATS,
                    PetMode, PetRecord, PetState, Vec3, _finite, clean_name, field_text, mode_char,
                    parse_mode, safe_id)
from .rules import clamp_mood

DEFAULT_HEADER = "PC1"
ROSTER_MAX_LENGTH = 1024
DEFAULT_MAX_PETS = 4


def round_half_even(v):
    return 0 if math.isnan(v) else int(round(v))


def f1(v):
    """One decimal, halves away from zero, computed as floor(|v| * 10 + 0.5) in doubles."""
    k = int(math.floor(abs(v) * 10.0 + 0.5))
    sign = "-" if v < 0 and k != 0 else ""
    return "%s%d.%d" % (sign, k // 10, k % 10)


def encode_roster(header, owner, pets, max_pets=DEFAULT_MAX_PETS):
    items = []
    for p in pets[:max_pets]:
        stay = "-" if p.stay is None else "%s:%s:%s" % (f1(p.stay.x), f1(p.stay.y), f1(p.stay.z))
        items.append(",".join([safe_id(p.id), field_text(p.kind), mode_char(p.mode), clean_name(p.name),
                               safe_id(p.home), str(round_half_even(p.happiness)), stay]))
    return "%s|%s|%s" % (header, safe_id(owner), ";".join(items))


def _int_text(s):
    """A whole number that fits 32 bits: optional sign, ASCII digits only."""
    t = s[1:] if s[:1] in "+-" else s
    return t.isascii() and t.isdigit() and abs(int(s)) <= 2147483647


_PLAIN_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")


def _coord(s):
    """A plain decimal number, finite and under 100000 in size, else None."""
    if not _PLAIN_NUMBER.match(s):
        return None
    v = float(s)
    return v if _finite(v, 100000) else None


def decode_roster(header, line, max_pets=DEFAULT_MAX_PETS):
    """Returns (owner, pets) or None when the line is not a roster with this header."""
    if not line or len(line) > ROSTER_MAX_LENGTH:
        return None
    parts = line.split("|")
    if len(parts) != 3 or parts[0] != header:
        return None
    owner = safe_id(parts[1])
    if not owner:
        return None
    pets = []
    if not parts[2]:
        return owner, pets
    for item in parts[2].split(";"):
        if len(pets) >= max_pets:
            break
        f = item.split(",")
        if len(f) < 7:
            continue
        p = PetRecord(id=safe_id(f[0]), owner=owner, kind=field_text(f[1]),
                      mode=parse_mode(f[2], PetMode.FOLLOW), name=clean_name(f[3]), home=safe_id(f[4]))
        if not p.id or not p.name:
            continue
        if _int_text(f[5]):
            p.happiness = clamp_mood(float(int(f[5])))
        if f[6] != "-":
            xyz = f[6].split(":")
            if len(xyz) == 3:
                c = [_coord(s) for s in xyz]
                if all(v is not None for v in c):
                    p.stay = Vec3(*c)
        pets.append(p)
    return owner, pets


# ---------------------------------------------------------------- save file

FORMAT_NAME = "pet-core"


class SaveFormatError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class LoadOptions:
    def __init__(self, max_pets=64, mode_fallback=PetMode.FOLLOW, mood=DEFAULT_MOOD, names=DEFAULT_NAMES):
        self.max_pets = max_pets
        self.mode_fallback = mode_fallback
        self.mood = mood
        self.names = names


def _num(d, k):
    v = d.get(k)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _int(d, k, fallback):
    v = _num(d, k)
    if v is None or math.isnan(v) or math.isinf(v):
        return fallback
    return int(round(v))


def _str(d, k):
    v = d.get(k)
    return v if isinstance(v, str) else ""


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def write_save(state):
    pets = []
    for p in state.pets:
        d = {"id": p.id, "owner": p.owner, "name": p.name, "kind": p.kind, "mode": p.mode.value,
             "happiness": p.happiness, "home": p.home}
        if p.stay is not None:
            d["stay"] = [p.stay.x, p.stay.y, p.stay.z]
        d.update({"fedDay": p.fed_day, "treatsDay": p.treats_day, "treatsToday": p.treats_today,
                  "petDay": p.pet_day, "petsToday": p.pets_today, "adoptedDay": p.adopted_day,
                  "locked": p.locked, "trusted": list(p.trusted), "extra": dict(p.extra)})
        pets.append(d)
    return json.dumps({"format": FORMAT_NAME, "version": CURRENT_VERSION, "treats": state.treats,
                       "lastDay": state.last_day, "pets": pets})


def read_save(text, o=None):
    o = o or LoadOptions()
    try:
        root = json.loads(text)
    except (ValueError, TypeError) as e:
        raise SaveFormatError("not_json", str(e))
    if not isinstance(root, dict):
        raise SaveFormatError("not_object", "save is not a JSON object")
    if "format" in root and root["format"] is not None and root["format"] != FORMAT_NAME:
        raise SaveFormatError("wrong_format", "save is not a pet-core save")
    version = _int(root, "version", -1)
    if version < 1:
        raise SaveFormatError("no_version", "save has no version")
    if version > CURRENT_VERSION:
        raise SaveFormatError("too_new", "save is version %d, newer than this library" % version)
    s = PetState(treats=_clamp(_int(root, "treats", 0), UNLIMITED_TREATS, MAX_TREATS),
                 last_day=max(-1, _int(root, "lastDay", -1)))
    pets = root.get("pets")
    if not isinstance(pets, list):
        return s
    for d in pets:
        if len(s.pets) >= o.max_pets:
            break
        if not isinstance(d, dict):
            continue
        h = _num(d, "happiness")
        p = PetRecord(
            id=safe_id(_str(d, "id")), owner=safe_id(_str(d, "owner")), name=clean_name(_str(d, "name"), o.names),
            kind=field_text(_str(d, "kind")), mode=parse_mode(_str(d, "mode"), o.mode_fallback),
            happiness=clamp_mood(float(o.mood.start if h is None else h), o.mood), home=safe_id(_str(d, "home")),
            fed_day=max(-1, _int(d, "fedDay", -1)), treats_day=max(-1, _int(d, "treatsDay", -1)),
            treats_today=_clamp(_int(d, "treatsToday", 0), 0, o.mood.max_treats_per_day),
            pet_day=max(-1, _int(d, "petDay", -1)), pets_today=_clamp(_int(d, "petsToday", 0), 0, 1000),
            adopted_day=max(0, _int(d, "adoptedDay", 0)),
            locked=d.get("locked") if isinstance(d.get("locked"), bool) else False)
        if not p.id or not p.name or s.get(p.id) is not None:
            continue
        stay = d.get("stay")
        if isinstance(stay, list) and len(stay) == 3 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in stay):
            v = Vec3(float(stay[0]), float(stay[1]), float(stay[2]))
            if v.is_finite(100000):
                p.stay = v
        trusted = d.get("trusted")
        if isinstance(trusted, list):
            for t in trusted:
                if isinstance(t, str):
                    tid = safe_id(t)
                    if tid and tid != p.owner and tid not in p.trusted:
                        p.trusted.append(tid)
        extra = d.get("extra")
        if isinstance(extra, dict):
            for k, v in extra.items():
                if isinstance(v, str):
                    p.extra[k] = v
        s.pets.append(p)
    return s
