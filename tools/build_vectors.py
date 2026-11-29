#!/usr/bin/env python3
"""Writes vectors/*.json, the conformance test vectors (SPEC section 13).

Expectations are written by hand from the rules in SPEC.md. The few that depend on the shared
random source (wander targets, name shuffles, new ids) are computed with the Python client and
are cross-checked by every other client: a vector only stays in this file once all clients agree.

Run from the repository root:  python3 tools/build_vectors.py
"""

import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "clients", "python"))
import pet_core as pc  # noqa: E402

OUT = os.path.join(ROOT, "vectors")


def write(suite, section, cases):
    for c in cases:
        assert "name" in c and "op" in c, c
    names = [c["name"] for c in cases]
    assert len(names) == len(set(names)), "duplicate case names in " + suite
    doc = {"suite": suite, "spec": "SPEC.md section " + section, "cases": cases}
    with open(os.path.join(OUT, suite + ".json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return len(cases)


def pet(pid, **kw):
    d = {"id": pid, "name": kw.pop("name", pid.upper())}
    d.update(kw)
    return d


# ------------------------------------------------------------------ random (10)

def random_cases():
    cases = []
    for seed in (42, 0, -1, 2026):
        r = pc.PetRandom(seed)
        uints = [r.next_uint() for _ in range(5)]
        r = pc.PetRandom(seed)
        doubles = [r.next_double() for _ in range(5)]
        cases.append({"name": "mulberry32 seed %d" % seed, "op": "random.sequence", "seed": seed,
                      "expect": {"uints": uints, "doubles": doubles}})
    r = pc.PetRandom(7)
    cases.append({"name": "nextInt(10) seed 7", "op": "random.ints", "seed": 7, "n": 10,
                  "expect": [r.next_int(10) for _ in range(8)]})
    cases.append({"name": "nextInt(0) is 0", "op": "random.ints", "seed": 7, "n": 0, "expect": [0, 0]})
    for args in ((1, 2, 3), (0, 0, 0), (-1, 5, 2026), (12, 987654, 1)):
        cases.append({"name": "hash3 %s" % (args,), "op": "random.hash3", "args": list(args),
                      "expect": pc.PetRandom.hash3(*args)})
    assert pc.PetRandom(42).next_uint() == 2581720956  # the published mulberry32(42) first output
    return cases


# ------------------------------------------------------------------ modes (3)

def mode_cases():
    c = []
    for text, fb, exp in [("Following", "wander", "follow"), (" STAY ", "follow", "stay"),
                          ("staying", "follow", "stay"), ("Wandering", "follow", "wander"),
                          ("h", "follow", "home"), ("w", "stay", "wander"), ("f", "home", "follow"),
                          ("homing", "wander", "wander"), ("", "follow", "follow"), (None, "stay", "stay"),
                          ("sit", "stay", "stay"), ("HOME", "follow", "home")]:
        c.append({"name": "parse %r fallback %s" % (text, fb), "op": "mode.parse", "text": text,
                  "fallback": fb, "expect": exp})
    for m, ch in [("follow", "f"), ("stay", "s"), ("wander", "w"), ("home", "h")]:
        c.append({"name": "char of " + m, "op": "mode.char", "mode": m, "expect": ch})
    for m, home, exp in [("follow", False, "stay"), ("follow", True, "stay"), ("stay", False, "follow"),
                         ("stay", True, "home"), ("home", True, "follow"), ("home", False, "follow"),
                         ("wander", True, "follow"), ("wander", False, "follow")]:
        c.append({"name": "hold cycle %s home=%s" % (m, home), "op": "mode.nextHold", "mode": m,
                  "hasHome": home, "expect": exp})
    for m, home, exp in [("home", False, "stay"), ("home", True, "home"), ("follow", False, "follow"),
                         ("wander", False, "wander"), ("stay", True, "stay")]:
        c.append({"name": "effective %s home=%s" % (m, home), "op": "mode.effective", "mode": m,
                  "hasHome": home, "expect": exp})
    c += [
        {"name": "set stay records the spot", "op": "mode.set", "pet": pet("a", mode="follow"), "mode": "stay",
         "spot": [1, 2, 3], "expect": {"ok": True, "pet": {"mode": "stay", "stay": [1, 2, 3]}}},
        {"name": "set home without a home is refused", "op": "mode.set", "pet": pet("a", mode="follow"),
         "mode": "home", "spot": [0, 0, 0], "expect": {"ok": False, "pet": {"mode": "follow", "stay": None}}},
        {"name": "set home clears the stay spot", "op": "mode.set",
         "pet": pet("a", mode="stay", home="barn", stay=[4, 0, 4]), "mode": "home", "spot": [9, 9, 9],
         "expect": {"ok": True, "pet": {"mode": "home", "stay": None, "home": "barn"}}},
        {"name": "set follow clears the stay spot", "op": "mode.set", "pet": pet("a", mode="stay", stay=[4, 0, 4]),
         "mode": "follow", "spot": [0, 0, 0], "expect": {"ok": True, "pet": {"mode": "follow", "stay": None}}},
        {"name": "set wander", "op": "mode.set", "pet": pet("a", mode="follow"), "mode": "wander",
         "spot": [0, 0, 0], "expect": {"ok": True, "pet": {"mode": "wander", "stay": None}}},
        {"name": "send is stay at the spot", "op": "mode.send", "pet": pet("a", mode="follow"),
         "spot": [12.5, 0, -3], "expect": {"pet": {"mode": "stay", "stay": [12.5, 0, -3]}}},
    ]
    return c


# ------------------------------------------------------------------ mood (4)

def mood_cases():
    c = []
    for v, exp in [(150, 100), (-5, 0), ("NaN", 70), (42.5, 42.5), (100, 100), (0, 0)]:
        c.append({"name": "clamp %s" % v, "op": "mood.clamp", "value": v, "expect": exp})

    def run(name, state, steps, rules=None):
        d = {"name": name, "op": "mood.run", "state": state, "steps": steps}
        if rules:
            d["rules"] = rules
        c.append(d)

    run("five pats a day count, the sixth does not", {"treats": 0, "lastDay": -1, "pets": [pet("a", happiness=70)]},
        [{"do": "pat", "pet": "a", "today": 1, "expect": 3}] * 5 + [
            {"do": "pat", "pet": "a", "today": 1, "expect": 0},
            {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 85, "petDay": 1, "petsToday": 6}]}},
            {"do": "pat", "pet": "a", "today": 2, "expect": 3},
            {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 88, "petDay": 2, "petsToday": 1}]}}])
    run("a pat stops at max", {"treats": 0, "lastDay": -1, "pets": [pet("a", happiness=99)]},
        [{"do": "pat", "pet": "a", "today": 3, "expect": 1},
         {"do": "pat", "pet": "a", "today": 3, "expect": 0},
         {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 100, "petsToday": 2}]}}])
    run("meal then snacks then full", {"treats": 5, "lastDay": -1, "pets": [pet("a", happiness=70)]},
        [{"do": "hungry", "pet": "a", "today": 3, "expect": True},
         {"do": "feed", "pet": "a", "today": 3, "expect": "fed"},
         {"do": "check", "expect": {"treats": 4, "pets": [{"id": "a", "happiness": 85, "fedDay": 3}]}},
         {"do": "feed", "pet": "a", "today": 3, "expect": "fed"},
         {"do": "feed", "pet": "a", "today": 3, "expect": "fed"},
         {"do": "wantsTreat", "pet": "a", "today": 3, "expect": False},
         {"do": "feed", "pet": "a", "today": 3, "expect": "full"},
         {"do": "check", "expect": {"treats": 2, "pets": [{"id": "a", "happiness": 93, "treatsToday": 3,
                                                            "treatsDay": 3, "fedDay": 3}]}},
         {"do": "hungry", "pet": "a", "today": 3, "expect": False},
         {"do": "hungry", "pet": "a", "today": 4, "expect": True},
         {"do": "wantsTreat", "pet": "a", "today": 4, "expect": True}])
    run("an empty bag feeds nothing", {"treats": 0, "lastDay": -1, "pets": [pet("a", happiness=50)]},
        [{"do": "feed", "pet": "a", "today": 2, "expect": "no_treats"},
         {"do": "check", "expect": {"treats": 0, "pets": [{"id": "a", "happiness": 50, "fedDay": -1,
                                                            "treatsDay": 2, "treatsToday": 0}]}}])
    run("full is checked before the bag",
        {"treats": 0, "lastDay": -1, "pets": [pet("a", treatsDay=2, treatsToday=3, fedDay=2)]},
        [{"do": "feed", "pet": "a", "today": 2, "expect": "full"}])
    run("an unlimited bag never runs out", {"treats": -1, "lastDay": -1, "pets": [pet("a", happiness=70)]},
        [{"do": "feed", "pet": "a", "today": 1, "expect": "fed"},
         {"do": "check", "expect": {"treats": -1, "pets": [{"id": "a", "happiness": 85}]}}])
    run("one treat a day when the rules say so",
        {"treats": 9, "lastDay": -1, "pets": [pet("a", happiness=70)]},
        [{"do": "feed", "pet": "a", "today": 1, "expect": "fed"},
         {"do": "feed", "pet": "a", "today": 1, "expect": "full"},
         {"do": "check", "expect": {"treats": 8}}], rules={"maxTreatsPerDay": 1})
    run("first advance only records the day", {"treats": 0, "lastDay": -1, "pets": [pet("a", happiness=70)]},
        [{"do": "advance", "today": 5, "expect": 0},
         {"do": "check", "expect": {"lastDay": 5, "pets": [{"id": "a", "happiness": 70}]}}])
    run("two days pass: unfed days cost happiness",
        {"treats": 0, "lastDay": 5, "pets": [pet("a", happiness=70, fedDay=5), pet("b", happiness=70)]},
        [{"do": "advance", "today": 7, "expect": 2},
         {"do": "check", "expect": {"lastDay": 7, "pets": [{"id": "a", "happiness": 58},
                                                           {"id": "b", "happiness": 46}]}}])
    run("catch-up is capped at seven days", {"treats": 0, "lastDay": 0, "pets": [pet("a", happiness=100)]},
        [{"do": "advance", "today": 30, "expect": 7},
         {"do": "check", "expect": {"lastDay": 30, "pets": [{"id": "a", "happiness": 16}]}}])
    run("a clock that went backwards only records the day",
        {"treats": 0, "lastDay": 10, "pets": [pet("a", happiness=70)]},
        [{"do": "advance", "today": 4, "expect": 0},
         {"do": "check", "expect": {"lastDay": 4, "pets": [{"id": "a", "happiness": 70}]}}])
    run("days before adoption do not count",
        {"treats": 0, "lastDay": 5, "pets": [pet("a", happiness=70, adoptedDay=7)]},
        [{"do": "advance", "today": 8, "expect": 3},
         {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 58}]}}])
    run("a negative day is ignored", {"treats": 0, "lastDay": 3, "pets": [pet("a", happiness=70)]},
        [{"do": "advance", "today": -1, "expect": 0}, {"do": "check", "expect": {"lastDay": 3}}])
    run("happiness stops at zero", {"treats": 0, "lastDay": 0, "pets": [pet("a", happiness=5)]},
        [{"do": "advance", "today": 1, "expect": 1},
         {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 0}]}}])
    run("same day twice applies nothing", {"treats": 0, "lastDay": 4, "pets": [pet("a", happiness=70)]},
        [{"do": "advance", "today": 4, "expect": 0}, {"do": "check", "expect": {"pets": [{"id": "a", "happiness": 70}]}}])
    for h, exp in [(29.9, True), (30, False), (0, True), (85, False)]:
        c.append({"name": "sad at %s" % h, "op": "mood.sad", "value": h, "expect": exp})
    return c


# ------------------------------------------------------------------ taming (5)

def taming_cases():
    c = []
    base = {"tameable": True, "alreadyPet": False, "enabled": True, "petCount": 0, "petLimit": 10,
            "itemsHeld": 8, "itemsRequired": 8}
    for name, over, res, ends in [
            ("all checks pass", {}, "ok", False),
            ("players and objects cannot be tamed", {"tameable": False}, "not_tameable", True),
            ("already a pet", {"alreadyPet": True}, "already_pet", True),
            ("taming disabled for the kind keeps the session", {"enabled": False}, "disabled", False),
            ("at the pet limit", {"petCount": 10}, "at_limit", True),
            ("over the pet limit", {"petCount": 12}, "at_limit", True),
            ("one item short", {"itemsHeld": 7}, "missing_items", True),
            ("more items than needed", {"itemsHeld": 64}, "ok", False),
            ("not tameable wins over everything", {"tameable": False, "alreadyPet": True, "enabled": False},
             "not_tameable", True),
            ("already pet before disabled", {"alreadyPet": True, "enabled": False}, "already_pet", True),
            ("disabled before the limit", {"enabled": False, "petCount": 10}, "disabled", False),
            ("limit before items", {"petCount": 10, "itemsHeld": 0}, "at_limit", True)]:
        q = dict(base)
        q.update(over)
        c.append({"name": "check: " + name, "op": "tame.check", "request": q,
                  "expect": {"result": res, "endsSession": ends}})
    for chance, roll, cancel, tamed, end in [(0.5, 0.49, False, True, True), (0.5, 0.5, False, False, False),
                                             (0.5, 0.7, True, False, True), (1.0, 0.9999999, False, True, True),
                                             (0.0, 0.0, False, False, False), (0.25, 0.2, True, True, True)]:
        c.append({"name": "attempt chance %s roll %s cancel %s" % (chance, roll, cancel), "op": "tame.attempt",
                  "chance": chance, "roll": roll, "cancelAfterFail": cancel,
                  "expect": {"tamed": tamed, "itemsConsumed": True, "endSession": end}})
    for chance, roll, exp in [(0.25, 0.2499, True), (0.25, 0.25, False), (1, 0, True), (0, 0, False)]:
        c.append({"name": "odds %s vs %s" % (chance, roll), "op": "odds", "chance": chance, "roll": roll,
                  "expect": exp})

    def bond(name, steps, rules=None):
        d = {"name": name, "op": "bond.run", "steps": steps}
        if rules:
            d["rules"] = rules
        c.append(d)

    bond("three spaced treats befriend", [
        {"do": "feed", "now": 0, "expect": "ate"},
        {"do": "feed", "now": 3, "expect": "too_soon"},
        {"do": "feeds", "expect": 1},
        {"do": "feed", "now": 6, "expect": "ate"},
        {"do": "trust", "now": 6, "expect": 2 / 3},
        {"do": "keepAway", "now": 6, "expect": 4 - 2.5 * 2 / 3},
        {"do": "feed", "now": 12, "expect": "befriended"},
        {"do": "trust", "now": 12, "expect": 1},
        {"do": "keepAway", "now": 12, "expect": 1.5},
        {"do": "remembers", "now": 612, "expect": True},
        {"do": "remembers", "now": 612.5, "expect": False}])
    bond("left too long it forgets", [
        {"do": "feed", "now": 0, "expect": "ate"},
        {"do": "feed", "now": 601, "expect": "ate"},
        {"do": "feeds", "expect": 1},
        {"do": "remembers", "now": 601, "expect": True},
        {"do": "trust", "now": 1202, "expect": 0},
        {"do": "keepAway", "now": 1202, "expect": 4}])
    bond("exactly the forget time still remembers", [
        {"do": "feed", "now": 0, "expect": "ate"},
        {"do": "feed", "now": 600, "expect": "ate"},
        {"do": "feeds", "expect": 2}])
    bond("a chance per treat (one lucky treat tames)", [
        {"do": "feed", "now": 0, "roll": 0.7, "expect": "refused"},
        {"do": "feeds", "expect": 0},
        {"do": "feed", "now": 3, "roll": 0.1, "expect": "too_soon"},
        {"do": "feed", "now": 6, "roll": 0.1, "expect": "befriended"},
        {"do": "feeds", "expect": 1}], rules={"chancePerFeed": 0.5, "feedsNeeded": 1})
    bond("nothing fed yet", [
        {"do": "trust", "now": 0, "expect": 0},
        {"do": "remembers", "now": 0, "expect": False},
        {"do": "keepAway", "now": 0, "expect": 4}])
    return c


# ------------------------------------------------------------------ follow (6)

BASE = {"mode": "follow", "pet": [0, 0, 0], "owner": [0, 0, 0], "ownerForward": [0, 0, 1], "ownerSpeed": 0,
        "ownerInVehicle": False, "hasHome": False, "home": [0, 0, 0], "hasStay": False, "stay": [0, 0, 0],
        "followDistance": 2, "homeWhenAway": False, "pathBroken": False, "night": False}


def follow_cases():
    c = []

    def run(name, steps, seed=1, base=None, rules=None):
        b = dict(BASE)
        b.update(base or {})
        d = {"name": name, "op": "follow.run", "seed": seed, "base": b, "steps": steps}
        if rules:
            d["rules"] = rules
        c.append(d)

    def mv(target, speed, pose="walk", reason="following"):
        return {"act": "move", "pose": pose, "target": target, "speed": speed, "reason": reason}

    def hold(pose, reason, target=None):
        d = {"act": "hold", "pose": pose, "speed": 0, "reason": reason}
        if target is not None:
            d["target"] = target
        return d

    def tp(target, reason):
        return {"act": "teleport", "pose": "stand", "target": target, "speed": 0, "reason": reason}

    run("walks after an owner who leaves", [
        {"input": {"owner": [5, 0, 0], "ownerSpeed": 1.5}, "dt": 0.1, "expect": mv([3, 0, 0], 1.8)}])
    run("walk speed matches a brisk owner", [
        {"input": {"owner": [5, 0, 0], "ownerSpeed": 2.6}, "dt": 0.1, "expect": mv([3, 0, 0], 2.6)}])
    run("start and stop slack stop chatter", [
        {"input": {"owner": [3.1, 0, 0]}, "dt": 0.1, "expect": hold("stand", "by_owner", [0, 0, 0])},
        {"input": {"owner": [3.3, 0, 0]}, "dt": 0.1, "expect": mv([1.3, 0, 0], 1.8)},
        {"input": {"pet": [1.0, 0, 0], "owner": [3.3, 0, 0]}, "dt": 0.1, "expect": mv([1.3, 0, 0], 1.8)},
        {"input": {"pet": [1.15, 0, 0], "owner": [3.3, 0, 0]}, "dt": 0.1, "expect": hold("stand", "by_owner")},
        {"input": {"pet": [0.5, 0, 0], "owner": [3.3, 0, 0]}, "dt": 0.1, "expect": hold("stand", "by_owner")}])
    run("runs when far behind", [
        {"input": {"owner": [9, 0, 0]}, "dt": 0.1, "expect": mv([7, 0, 0], 5.5, "run", "catching_up")}])
    run("runs when the owner sprints", [
        {"input": {"owner": [4, 0, 0], "ownerSpeed": 4}, "dt": 0.1, "expect": mv([2, 0, 0], 5.5, "run", "catching_up")}])
    run("run speed scales with a fast owner", [
        {"input": {"owner": [4, 0, 0], "ownerSpeed": 6}, "dt": 0.1, "expect": mv([2, 0, 0], 6.9, "run", "catching_up")}])
    run("run speed is capped", [
        {"input": {"owner": [4, 0, 0], "ownerSpeed": 10}, "dt": 0.1, "expect": mv([2, 0, 0], 9, "run", "catching_up")}])
    run("follow distance has a floor", [
        {"input": {"owner": [3, 0, 0], "followDistance": 0}, "dt": 0.1, "expect": mv([2.5, 0, 0], 1.8)}])
    run("sits then lies down by a still owner", [
        {"input": {"owner": [1, 0, 0]}, "dt": 1, "repeat": 2, "expect": hold("stand", "by_owner")},
        {"input": {"owner": [1, 0, 0]}, "dt": 1, "expect": hold("sit", "by_owner")},
        {"input": {"owner": [1, 0, 0]}, "dt": 1, "repeat": 11, "expect": hold("sit", "by_owner")},
        {"input": {"owner": [1, 0, 0]}, "dt": 1, "expect": hold("lie", "by_owner")},
        {"input": {"owner": [1, 0, 0], "ownerSpeed": 1}, "dt": 1, "expect": hold("stand", "by_owner")}])
    run("too far behind: appears behind the owner", [
        {"input": {"owner": [50, 0, 0]}, "dt": 0.1, "expect": tp([50, 0, -2.5], "too_far")}])
    run("too far counts height", [
        {"input": {"owner": [0, 46, 0]}, "dt": 0.1, "expect": tp([0, 46, -2.5], "too_far")}])
    run("behind uses the owner's facing", [
        {"input": {"owner": [50, 0, 0], "ownerForward": [3, 0, 0]}, "dt": 0.1, "expect": tp([47.5, 0, 0], "too_far")}])
    run("no facing: behind is -Z", [
        {"input": {"owner": [50, 0, 0], "ownerForward": [0, 0, 0]}, "dt": 0.1, "expect": tp([50, 0, -2.5], "too_far")}])
    run("a broken path for over three seconds teleports", [
        {"input": {"owner": [6, 0, 0], "pathBroken": True}, "dt": 1, "repeat": 3, "expect": mv([4, 0, 0], 1.8)},
        {"input": {"owner": [6, 0, 0], "pathBroken": True}, "dt": 1, "expect": tp([6, 0, -2.5], "no_path")},
        {"input": {"owner": [6, 0, 0], "pathBroken": True}, "dt": 1, "expect": mv([4, 0, 0], 1.8)}])
    run("a broken path close by does not teleport", [
        {"input": {"owner": [4, 0, 0], "pathBroken": True}, "dt": 1, "repeat": 6, "expect": mv([2, 0, 0], 1.8)}])
    run("waits while the owner drives, catches up after", [
        {"input": {"owner": [3, 0, 0], "ownerInVehicle": True}, "dt": 0.1, "expect": hold("sit", "owner_in_vehicle", [0, 0, 0])},
        {"input": {"owner": [80, 0, 0], "ownerInVehicle": True}, "dt": 0.1, "expect": hold("sit", "owner_in_vehicle")},
        {"input": {"owner": [20, 0, 0], "ownerSpeed": 1}, "dt": 0.1, "expect": tp([20, 0, -2.5], "owner_left_vehicle")}])
    run("owner gets out nearby: just follows", [
        {"input": {"owner": [3, 0, 0], "ownerInVehicle": True}, "dt": 0.1, "expect": hold("sit", "owner_in_vehicle")},
        {"input": {"owner": [5, 0, 0]}, "dt": 0.1, "expect": mv([3, 0, 0], 1.8)}])
    home = {"hasHome": True, "home": [100, 0, 0], "homeWhenAway": True}
    r = pc.FollowController(3)
    fi = lambda **kw: pc.FollowInput(**{**dict(mode=pc.PetMode.FOLLOW, owner_forward=pc.Vec3(0, 0, 1),
                                                follow_distance=2, has_home=True, home=pc.Vec3(100, 0, 0),
                                                home_when_away=True), **kw})
    r.tick(fi(owner_in_vehicle=True), 0.1)
    w = r.tick(fi(pet=pc.Vec3(100, 0, 0), owner=pc.Vec3(50, 0, 0), owner_in_vehicle=True), 0.1)
    run("owner drives off with pets-home-when-away: goes home and potters", [
        {"input": {"ownerInVehicle": True}, "dt": 0.1, "expect": dict(tp([100, 0, 0], "home_teleport"), awayAtHome=True)},
        {"input": {"pet": [100, 0, 0], "owner": [50, 0, 0], "ownerInVehicle": True}, "dt": 0.1,
         "expect": dict(mv([w.target.x, w.target.y, w.target.z], 1.1, "walk", "wandering"),
                        targetWithin={"centre": [100, 0, 0], "min": 1, "max": 5}, awayAtHome=True)},
        {"input": {"pet": [100, 0, 0], "owner": [140, 0, 0]}, "dt": 0.1, "expect": {"act": "move", "reason": "wandering", "awayAtHome": True}},
        {"input": {"pet": [100, 0, 0], "owner": [110, 0, 0]}, "dt": 0.1,
         "expect": dict(mv([108, 0, 0], 5.5, "run", "catching_up"), awayAtHome=False)}], seed=3, base=home)
    run("recall brings a pet home-when-away back", [
        {"input": {"ownerInVehicle": True}, "dt": 0.1, "expect": {"act": "teleport", "awayAtHome": True}},
        {"do": "recall"},
        {"input": {"pet": [100, 0, 0], "owner": [0, 0, 0]}, "dt": 0.1,
         "expect": dict(tp([0, 0, -2.5], "too_far"), awayAtHome=False)}], base=home)
    run("without a home a driving owner just leaves it sitting", [
        {"input": {"ownerInVehicle": True, "hasHome": False}, "dt": 0.1, "expect": dict(hold("sit", "owner_in_vehicle"), awayAtHome=False)}],
        base={"homeWhenAway": True})
    st = {"mode": "stay", "hasStay": True, "stay": [0, 0, 0]}
    run("stay: sits, then lies after twenty seconds", [
        {"input": {}, "dt": 1, "repeat": 20, "expect": hold("sit", "staying", [0, 0, 0])},
        {"input": {}, "dt": 1, "expect": hold("lie", "staying")}], base=st)
    run("stay: walks back from a little way off", [
        {"input": {"pet": [3, 0, 0]}, "dt": 0.1, "expect": mv([0, 0, 0], 1.8, "walk", "stay_walk")}], base=st)
    run("stay: runs to a spot it was sent to", [
        {"input": {"pet": [10, 0, 0]}, "dt": 0.1, "expect": mv([0, 0, 0], 5.5, "run", "stay_run")}], base=st)
    run("stay: teleports back from far away", [
        {"input": {"pet": [41, 0, 0]}, "dt": 0.1, "expect": tp([0, 0, 0], "stay_teleport")}], base=st)
    run("stay: teleports back when the path stays broken", [
        {"input": {"pet": [4, 0, 0], "pathBroken": True}, "dt": 1, "repeat": 3, "expect": mv([0, 0, 0], 1.8, "walk", "stay_walk")},
        {"input": {"pet": [4, 0, 0], "pathBroken": True}, "dt": 1, "expect": tp([0, 0, 0], "stay_teleport")}], base=st)
    run("stay: being moved resets the lie-down timer", [
        {"input": {}, "dt": 1, "repeat": 15, "expect": hold("sit", "staying")},
        {"input": {"pet": [2, 0, 0]}, "dt": 1, "expect": {"act": "move"}},
        {"input": {}, "dt": 1, "repeat": 10, "expect": hold("sit", "staying")}], base=st)
    run("stay without a spot holds where it is", [
        {"input": {"pet": [7, 0, 0]}, "dt": 0.1, "expect": hold("sit", "staying", [7, 0, 0])}], base={"mode": "stay"})
    run("home without a home acts like stay", [
        {"input": {"pet": [3, 0, 0]}, "dt": 0.1, "expect": mv([0, 0, 0], 1.8, "walk", "stay_walk")}],
        base={"mode": "home", "hasStay": True, "stay": [0, 0, 0]})
    run("home: teleports home from far away", [
        {"input": {"pet": [50, 0, 10]}, "dt": 0.1, "expect": tp([10, 0, 10], "home_teleport")}],
        base={"mode": "home", "hasHome": True, "home": [10, 0, 10]})

    # Home pottering with exact random targets (seed 7), arrival simulated by moving the pet to the target.
    ctl = pc.FollowController(7)
    hb = dict(mode=pc.PetMode.HOME, has_home=True, home=pc.Vec3(10, 0, 10), follow_distance=2,
              owner=pc.Vec3(60, 0, 60), owner_forward=pc.Vec3(0, 0, 1))
    steps = []
    petpos = pc.Vec3(10, 0, 10)
    for k in range(40):
        d = ctl.tick(pc.FollowInput(pet=petpos, **hb), 1.0)
        e = {"act": d.act, "pose": d.pose, "reason": d.reason, "speed": d.speed,
             "target": [d.target.x, d.target.y, d.target.z]}
        if d.act == "move":
            e["targetWithin"] = {"centre": [10, 0, 10], "min": 1, "max": 5}
        steps.append({"input": {"pet": [petpos.x, petpos.y, petpos.z]}, "dt": 1, "expect": e})
        if d.act == "move":
            petpos = d.target  # arrives by the next tick
    acts = {s["expect"]["reason"] for s in steps}
    assert {"wandering", "resting"} <= acts, acts
    run("home: wanders, rests and naps within its radius (seed 7)", steps, seed=7,
        base={"mode": "home", "hasHome": True, "home": [10, 0, 10], "owner": [60, 0, 60]})
    nb = dict(hb)
    ctl = pc.FollowController(11)
    steps = []
    petpos = pc.Vec3(10, 0, 10)
    for k in range(40):
        d = ctl.tick(pc.FollowInput(pet=petpos, night=True, **nb), 1.0)
        e = {"act": d.act, "pose": d.pose, "reason": d.reason, "target": [d.target.x, d.target.y, d.target.z]}
        steps.append({"input": {"pet": [petpos.x, petpos.y, petpos.z]}, "dt": 1, "expect": e})
        if d.act == "move":
            petpos = d.target
    assert "napping" in {s["expect"]["reason"] for s in steps}
    run("home at night naps more (seed 11)", steps, seed=11,
        base={"mode": "home", "hasHome": True, "home": [10, 0, 10], "owner": [60, 0, 60], "night": True})
    run("wander roams round where it was let loose, never teleports", [
        {"input": {"pet": [5, 0, 5]}, "dt": 0.1,
         "expect": {"act": "move", "pose": "walk", "reason": "wandering", "speed": 1.1,
                    "targetWithin": {"centre": [5, 0, 5], "min": 1, "max": 12}}},
        {"input": {"pet": [200, 0, 5]}, "dt": 0.1, "expect": {"act": "move", "reason": "wandering",
                                                            "targetWithin": {"centre": [5, 0, 5], "min": 1, "max": 12}}}],
        base={"mode": "wander", "owner": [500, 0, 500]})
    run("wander anchor resets after another mode", [
        {"input": {"pet": [5, 0, 5]}, "dt": 0.1, "expect": {"act": "move", "targetWithin": {"centre": [5, 0, 5], "min": 1, "max": 12}}},
        {"input": {"pet": [5, 0, 5], "mode": "stay"}, "dt": 0.1, "expect": {"act": "hold"}},
        {"input": {"pet": [100, 0, 100], "mode": "wander"}, "dt": 0.1,
         "expect": {"act": "move", "targetWithin": {"centre": [100, 0, 100], "min": 1, "max": 12}}}],
        base={"mode": "wander", "owner": [500, 0, 500]})
    run("tuned rules: a Minecraft-sized teleport distance", [
        {"input": {"owner": [20, 0, 0]}, "dt": 0.05, "expect": tp([20, 0, -3.5], "too_far")}],
        base={"followDistance": 3}, rules={"teleportDistance": 16})
    run("negative dt counts as zero", [
        {"input": {"owner": [1, 0, 0]}, "dt": -5, "repeat": 10, "expect": hold("stand", "by_owner")}])
    for name, inp, exp in [("behind: facing +Z", {"owner": [1, 2, 3]}, [1, 2, 0.5]),
                           ("behind: facing -X, follow 4", {"owner": [0, 0, 0], "ownerForward": [-2, 5, 0], "followDistance": 4}, [4.5, 0, 0]),
                           ("behind: no facing", {"owner": [0, 0, 0], "ownerForward": [0, 1, 0]}, [0, 0, -2.5])]:
        b = dict(BASE)
        b.update(inp)
        c.append({"name": name, "op": "follow.behind", "input": b, "expect": exp})
    return c


# ------------------------------------------------------------------ commands (7)

def command_cases():
    c = []

    def press(name, steps):
        c.append({"name": name, "op": "press.run", "steps": steps})

    press("quick tap", [{"do": "start", "id": "a", "now": 0},
                        {"do": "tick", "now": 0.1, "keyDown": True, "onPet": True, "expect": "pending"},
                        {"do": "tick", "now": 0.2, "keyDown": False, "onPet": True, "expect": "tap"},
                        {"do": "active", "expect": False},
                        {"do": "tick", "now": 0.3, "keyDown": False, "onPet": True, "expect": "none"}])
    press("hold fires once", [{"do": "start", "id": "a", "now": 0},
                              {"do": "tick", "now": 0.25, "keyDown": True, "onPet": True, "expect": "pending"},
                              {"do": "fill", "now": 0.31, "expect": 0.5},
                              {"do": "tick", "now": 0.5, "keyDown": True, "onPet": True, "expect": "hold"},
                              {"do": "fill", "now": 0.6, "expect": 0},
                              {"do": "tick", "now": 0.7, "keyDown": True, "onPet": True, "expect": "none"},
                              {"do": "active", "expect": True},
                              {"do": "tick", "now": 0.8, "keyDown": False, "onPet": True, "expect": "none"},
                              {"do": "active", "expect": False}])
    press("a slow release without a hold tick is nothing", [
        {"do": "start", "id": "a", "now": 0},
        {"do": "tick", "now": 0.6, "keyDown": False, "onPet": True, "expect": "none"}])
    press("a short look-away is forgiven", [
        {"do": "start", "id": "a", "now": 0},
        {"do": "tick", "now": 0.1, "keyDown": True, "onPet": False, "expect": "pending"},
        {"do": "tick", "now": 0.2, "keyDown": True, "onPet": True, "expect": "pending"},
        {"do": "tick", "now": 0.5, "keyDown": True, "onPet": True, "expect": "hold"}])
    press("a long look-away swallows the press", [
        {"do": "start", "id": "a", "now": 0},
        {"do": "tick", "now": 0.1, "keyDown": True, "onPet": False, "expect": "pending"},
        {"do": "tick", "now": 0.2, "keyDown": True, "onPet": False, "expect": "pending"},
        {"do": "tick", "now": 0.36, "keyDown": True, "onPet": False, "expect": "none"},
        {"do": "tick", "now": 0.6, "keyDown": True, "onPet": True, "expect": "none"},
        {"do": "active", "expect": True},
        {"do": "tick", "now": 0.7, "keyDown": False, "onPet": True, "expect": "none"},
        {"do": "active", "expect": False}])
    press("fill waits for the delay", [{"do": "start", "id": "a", "now": 0},
                                       {"do": "fill", "now": 0.1, "expect": 0},
                                       {"do": "fill", "now": 0.12, "expect": 0},
                                       {"do": "fill", "now": 0.5, "expect": 1},
                                       {"do": "fill", "now": 2, "expect": 1}])
    press("no press going on", [{"do": "tick", "now": 1, "keyDown": True, "onPet": True, "expect": "none"},
                                {"do": "fill", "now": 1, "expect": 0}, {"do": "active", "expect": False}])
    press("a new press replaces the old one", [{"do": "start", "id": "a", "now": 0},
                                               {"do": "start", "id": "b", "now": 0.1},
                                               {"do": "id", "expect": "b"},
                                               {"do": "tick", "now": 0.2, "keyDown": False, "onPet": True, "expect": "tap"}])
    press("cancel ends the press", [{"do": "start", "id": "a", "now": 0}, {"do": "cancel"},
                                    {"do": "active", "expect": False},
                                    {"do": "tick", "now": 0.6, "keyDown": True, "onPet": True, "expect": "none"}])
    press("tuned hold time", [{"do": "rules", "rules": {"holdSeconds": 1.0}},
                              {"do": "start", "id": "a", "now": 0},
                              {"do": "tick", "now": 0.6, "keyDown": True, "onPet": True, "expect": "pending"},
                              {"do": "tick", "now": 1.0, "keyDown": True, "onPet": True, "expect": "hold"}])
    eye = [0, 1.6, 0]
    for name, hit, hp, ny, sampled, nav, res, tgt in [
            ("ok: lands on the walkable point", True, [0, 0, 10], 1, True, [0.5, 0.1, 10], "ok", [0.5, 0.1, 10]),
            ("sky: no spot", False, [0, 0, 0], 1, True, [0, 0, 0], "no_spot", [0, 0, 0]),
            ("past the range", True, [0, 0, 31], 1, True, [0, 0, 31], "too_far", [0, 0, 31]),
            ("just inside the range", True, [0, 0, 29.9], 1, True, [0, 0, 29.9], "ok", [0, 0, 29.9]),
            ("a wall is not ground", True, [0, 1, 10], 0.2, True, [0, 0, 10], "not_ground", [0, 1, 10]),
            ("a slope at the limit is ground", True, [0, 0, 10], 0.6, True, [0, 0, 10], "ok", [0, 0, 10]),
            ("no walkable point", True, [0, 0, 10], 1, False, [0, 0, 0], "no_path", [0, 0, 10]),
            ("walkable point too far sideways", True, [0, 0, 10], 1, True, [1.3, 0, 10], "no_path", [0, 0, 10]),
            ("walkable point far below (a roof)", True, [0, 0, 10], 1, True, [0, -2, 10], "no_path", [0, 0, 10])]:
        c.append({"name": "send: " + name, "op": "send.validate", "from": eye, "hit": hit, "hitPoint": hp,
                  "normalY": ny, "sampled": sampled, "navPoint": nav, "expect": {"result": res, "target": tgt}})
    pets = [{"id": "a", "mode": "follow", "distance": 5}, {"id": "b", "mode": "stay", "distance": 1},
            {"id": "c", "mode": "follow", "distance": 2}, {"id": "d", "mode": "home", "distance": 0.5},
            {"id": "e", "mode": "follow", "distance": 2}, {"id": "", "mode": "follow", "distance": 0}]
    c += [{"name": "pick: the nearest following pet", "op": "send.pick", "pets": pets, "all": False, "expect": ["c"]},
          {"name": "pick all: following pets nearest first, ties in order", "op": "send.pick", "pets": pets,
           "all": True, "expect": ["c", "e", "a"]},
          {"name": "pick: nobody following", "op": "send.pick", "pets": pets[1:2] + pets[3:4], "all": True, "expect": []},
          {"name": "pick: wandering pets are left alone", "op": "send.pick",
           "pets": [{"id": "w", "mode": "wander", "distance": 1}], "all": False, "expect": []}]
    for idx, cnt, exp in [(0, 1, [1, 0, 1]), (0, 4, [1.9, 0, 1]), (1, 4, [1, 0, 1.9]), (2, 4, [0.1, 0, 1]),
                          (-1, 4, [1, 0, 1]), (1, 3, [1 + math.cos(2 * math.pi / 3) * 0.9, 0, 1 + math.sin(2 * math.pi / 3) * 0.9])]:
        c.append({"name": "spread %d of %d" % (idx, cnt), "op": "send.spread", "spot": [1, 0, 1], "index": idx,
                  "count": cnt, "expect": exp})
    e = [0, 1.5, 0]
    f = [0, 0, 1]
    for name, pts, exp, fwd in [
            ("straight ahead", [[0, 1.5, 5]], 0, f),
            ("a little off the ray", [[0.5, 1.5, 5]], 0, f),
            ("outside the cone", [[0.7, 1.5, 5]], -1, f),
            ("behind the eye", [[0, 1.5, -5]], -1, f),
            ("beyond the range", [[0, 1.5, 31]], -1, f),
            ("the clearly nearer to the ray wins", [[0.3, 1.5, 10], [0, 1.5, 5]], 1, f),
            ("near-tie: the nearer pet wins", [[0.1, 1.5, 10], [0.05, 1.5, 4]], 1, f),
            ("near-tie: a farther pet does not take over", [[0.05, 1.5, 4], [0, 1.5, 10]], 0, f),
            ("no forward", [[0, 1.5, 5]], -1, [0, 0, 0]),
            ("the cone widens with distance (miss)", [[1.0, 1.5, 25]], -1, f),
            ("the cone widens with distance (hit)", [[0.8, 1.5, 25]], 0, f),
            ("forward need not be unit length", [[0, 1.5, 5]], 0, [0, 0, 7])]:
        c.append({"name": "looked at: " + name, "op": "send.lookedAt", "eye": e, "forward": fwd, "points": pts,
                  "expect": exp})
    return c


# ------------------------------------------------------------------ access (9)

def access_cases():
    c = []
    unlocked = pet("a", owner="alice")
    locked = pet("a", owner="alice", locked=True, trusted=["carol"])
    for name, p, player, cmd, rules, exp in [
            ("anyone may pat an unlocked pet", unlocked, "bob", "pat", None, "ok"),
            ("anyone may mount an unlocked pet", unlocked, "bob", "mount", None, "ok"),
            ("only the owner gives orders", unlocked, "bob", "follow", None, "not_owner"),
            ("only the owner manages", unlocked, "bob", "rename", None, "not_owner"),
            ("the owner gives orders", unlocked, "alice", "gather", None, "ok"),
            ("the owner may release", unlocked, "alice", "release", None, "ok"),
            ("a stranger may not pat a locked pet", locked, "bob", "pat", None, "no_access"),
            ("a stranger may not mount a locked pet", locked, "bob", "mount", None, "no_access"),
            ("a trusted player may pat a locked pet", locked, "carol", "pat", None, "ok"),
            ("a trusted player may mount a locked pet", locked, "carol", "mount", None, "ok"),
            ("a trusted player may not order by default", locked, "carol", "stay", None, "not_owner"),
            ("a trusted player may order when allowed", locked, "carol", "stay", {"trustedCanOrder": True}, "ok"),
            ("trusted-can-order does not open orders to strangers", locked, "bob", "stay", {"trustedCanOrder": True}, "not_owner"),
            ("a trusted player may not manage", locked, "carol", "lock", {"trustedCanOrder": True}, "not_owner"),
            ("the owner may view a locked pet", locked, "alice", "view", None, "ok"),
            ("nobody (empty id) on a locked pet", locked, "", "view", None, "no_access"),
            ("nobody (empty id) on an unlocked pet", unlocked, "", "view", None, "ok"),
            ("nobody (empty id) cannot order", pet("a", owner=""), "", "follow", None, "not_owner")]:
        d = {"name": name, "op": "access.authorize", "pet": p, "player": player, "command": cmd, "expect": exp}
        if rules:
            d["rules"] = rules
        c.append(d)
    for cmd, grp in [("view", "interact"), ("feed", "interact"), ("recall", "order"), ("send", "order"),
                     ("transfer", "manage"), ("untrust", "manage")]:
        c.append({"name": "group of " + cmd, "op": "access.group", "command": cmd, "expect": grp})
    c += [
        {"name": "grant adds a trusted player", "op": "access.grant", "pet": unlocked, "player": "bob",
         "expect": {"changed": True, "pet": {"trusted": ["bob"]}}},
        {"name": "grant twice changes nothing", "op": "access.grant", "pet": pet("a", owner="alice", trusted=["bob"]),
         "player": "bob", "expect": {"changed": False, "pet": {"trusted": ["bob"]}}},
        {"name": "the owner is never on the trusted list", "op": "access.grant", "pet": unlocked, "player": "alice",
         "expect": {"changed": False, "pet": {"trusted": []}}},
        {"name": "grant an empty id", "op": "access.grant", "pet": unlocked, "player": "",
         "expect": {"changed": False, "pet": {"trusted": []}}},
        {"name": "grant cleans the id", "op": "access.grant", "pet": unlocked, "player": "dave!",
         "expect": {"changed": True, "pet": {"trusted": ["dave"]}}},
        {"name": "revoke removes", "op": "access.revoke", "pet": pet("a", owner="alice", trusted=["bob", "carol"]),
         "player": "bob", "expect": {"changed": True, "pet": {"trusted": ["carol"]}}},
        {"name": "revoke someone not trusted", "op": "access.revoke", "pet": pet("a", owner="alice", trusted=["bob"]),
         "player": "zed", "expect": {"changed": False, "pet": {"trusted": ["bob"]}}},
        {"name": "transfer to a trusted player", "op": "access.transfer",
         "pet": pet("a", owner="alice", trusted=["bob", "carol"]), "from": "alice", "to": "bob",
         "recipientCount": 0, "recipientLimit": 10,
         "expect": {"result": "ok", "pet": {"owner": "bob", "trusted": ["carol"]}}},
        {"name": "transfer by someone else", "op": "access.transfer", "pet": unlocked, "from": "bob", "to": "carol",
         "recipientCount": 0, "recipientLimit": 10, "expect": {"result": "not_owner", "pet": {"owner": "alice"}}},
        {"name": "transfer to yourself", "op": "access.transfer", "pet": unlocked, "from": "alice", "to": "alice",
         "recipientCount": 0, "recipientLimit": 10, "expect": {"result": "same_owner", "pet": {"owner": "alice"}}},
        {"name": "transfer to nobody", "op": "access.transfer", "pet": unlocked, "from": "alice", "to": "!!",
         "recipientCount": 0, "recipientLimit": 10, "expect": {"result": "same_owner", "pet": {"owner": "alice"}}},
        {"name": "transfer to a full roster", "op": "access.transfer", "pet": unlocked, "from": "alice", "to": "bob",
         "recipientCount": 10, "recipientLimit": 10,
         "expect": {"result": "recipient_at_limit", "pet": {"owner": "alice"}}},
        {"name": "owned by: roster order", "op": "access.ownedBy",
         "pets": [pet("a", owner="alice"), pet("b", owner="bob"), pet("c", owner="alice")], "owner": "alice",
         "expect": ["a", "c"]},
    ]
    return c


# ------------------------------------------------------------------ naming (8) and ids (2.1)

WP_NAMES = {"maxLength": 20, "extraChars": "'_-", "reserved": ["cancel"], "defaultTemplate": "{owner}'s_Pet"}


def naming_cases():
    c = []
    for raw, exp in [("Biscuit", "Biscuit"), ("  Max  ", "Max"), ("Sir Barks-a-Lot!!", "Sir Barks-a-Lot"),
                     ("O'Malley", "O'Malley"), ("a,b;c|d", "abcd"), ("Bartholomew the Great", "Bartholomew the"),
                     ("Zoë", "Zoë"), ("名前", "名前"), ("x²", "x"), ("Rex_2", "Rex2"), ("", ""), ("!!!", ""),
                     ("<b>Rex</b>", "bRexb"), ("Re\tx", "Rex"), (None, "")]:
        c.append({"name": "clean %r" % raw, "op": "name.clean", "raw": raw, "expect": exp})
    c.append({"name": "clean with Minecraft-style rules keeps underscores", "op": "name.clean", "raw": "Steve's_Pet",
              "rules": WP_NAMES, "expect": "Steve's_Pet"})
    for raw, taken, rules, res, name in [
            ("Biscuit", [], None, "ok", "Biscuit"), ("biscuit", ["Biscuit"], None, "taken", "biscuit"),
            ("Cancel", [], None, "reserved", "Cancel"), ("!!!", [], None, "empty", ""),
            ("Bartholomew the Great", [], None, "too_long", "Bartholomew the Great"),
            ("  Max  ", ["Rex"], None, "ok", "Max"), ("Rex!", ["rex"], None, "taken", "Rex"),
            ("Bartholomew the Great", [], WP_NAMES, "ok", "BartholomewtheGreat"),
            ("Constantinople the Magnificent", [], WP_NAMES, "too_long", "ConstantinopletheMagnificent"),
            ("Steve's_Pet", ["Other"], WP_NAMES, "ok", "Steve's_Pet"),
            ("exactly sixteen!", [], None, "ok", "exactly sixteen")]:
        d = {"name": "validate %r taken %s%s" % (raw, taken, " (Minecraft rules)" if rules else ""),
             "op": "name.validate", "raw": raw, "taken": taken, "expect": {"result": res, "name": name}}
        if rules:
            d["rules"] = rules
        c.append(d)
    for owner, rules, exp in [("Steve", None, "Steve's pet"), ("Alexandria", None, "Alexandria's pet"),
                              ("Maximilianus", None, "Maximilianus's p"), ("Steve", WP_NAMES, "Steve's_Pet"),
                              ("", None, "'s pet")]:
        d = {"name": "default name for %r%s" % (owner, " (Minecraft rules)" if rules else ""), "op": "name.default",
             "owner": owner, "expect": exp}
        if rules:
            d["rules"] = rules
        c.append(d)
    dogs = ["Biscuit", "Buddy", "Rex", "Daisy", "Max", "Luna", "Pepper", "Scout", "Rosie", "Duke", "Waffles", "Bandit"]
    for count, seed, taken in [(3, 7, ["Rex"]), (5, 1, []), (4, 99, ["biscuit", "BUDDY"]), (2, 3, dogs), (0, 5, [])]:
        c.append({"name": "suggest %d seed %d taken %d" % (count, seed, len(taken)), "op": "name.suggest", "pool": dogs,
                  "count": count, "seed": seed, "taken": taken, "expect": pc.suggest_names(dogs, count, seed, taken)})
    assert "Rex" not in c[-5]["expect"]
    return c


def id_cases():
    c = []
    for raw, exp in [("p1a2b3", "p1a2b3"), ("../etc", "etc"), ("a b", "ab"), ("x_y-z", "x_y-z"), ("a" * 70, "a" * 64),
                     ("é1", "é1"), ("", ""), (None, "")]:
        c.append({"name": "safe %r" % (raw if raw is None or len(raw) < 20 else raw[:8] + "..."), "op": "id.safe",
                  "raw": raw, "expect": exp})
    for raw, exp in [("dog.mutt.tan", "dog.mutt.tan"), ("dog mutt|tan", "dogmutttan"), ("cat_tabby-2", "cat_tabby-2")]:
        c.append({"name": "field %r" % raw, "op": "id.field", "raw": raw, "expect": exp})
    first = pc.new_id(pc.PetRandom(1), [])
    second = pc.new_id(pc.PetRandom(1), [first])
    c += [{"name": "new id seed 1", "op": "id.new", "seed": 1, "taken": [], "expect": first},
          {"name": "new id skips a taken one", "op": "id.new", "seed": 1, "taken": [first], "expect": second},
          {"name": "new id seed 2026", "op": "id.new", "seed": 2026, "taken": [], "expect": pc.new_id(pc.PetRandom(2026), [])}]
    assert first != second and len(first) == 7 and first[0] == "p"
    return c


# ------------------------------------------------------------------ roster (11)

def roster_cases():
    c = []
    a = pet("p1a2b3c", kind="dog.mutt.tan", mode="follow", name="Biscuit", happiness=72.5)
    b = pet("p0000ff", kind="cat.tabby.brown", mode="stay", name="Mittens", home="barn", happiness=73.5,
            stay=[1.25, -0.04, 10])
    line = ("PC1|player0001|p1a2b3c,dog.mutt.tan,f,Biscuit,,72,-;"
            "p0000ff,cat.tabby.brown,s,Mittens,barn,74,1.3:0.0:10.0")
    c += [
        {"name": "encode two pets", "op": "roster.encode", "header": "PC1", "owner": "player0001",
         "pets": [a, b], "expect": line},
        {"name": "encode no pets", "op": "roster.encode", "header": "PC1", "owner": "alice", "pets": [], "expect": "PC1|alice|"},
        {"name": "encode caps the pet count", "op": "roster.encode", "header": "PC1", "owner": "alice", "maxPets": 2,
         "pets": [pet("a", happiness=50), pet("b", happiness=50), pet("c", happiness=50)],
         "expect": "PC1|alice|a,,f,A,,50,-;b,,f,B,,50,-"},
        {"name": "encode wander, cleans names and owner", "op": "roster.encode", "header": "PC1", "owner": "al ice",
         "pets": [pet("w1", mode="wander", name="Rex,|;", kind="wolf", happiness=100.4)],
         "expect": "PC1|alice|w1,wolf,w,Rex,,100,-"},
        {"name": "encode rounds happiness half to even", "op": "roster.encode", "header": "PC1", "owner": "o",
         "pets": [pet("a", happiness=0.5), pet("b", happiness=1.5), pet("c", happiness=99.6)],
         "expect": "PC1|o|a,,f,A,,0,-;b,,f,B,,2,-;c,,f,C,,100,-"},
        {"name": "decode two pets", "op": "roster.decode", "header": "PC1", "line": line,
         "expect": {"ok": True, "owner": "player0001", "pets": [
             {"id": "p1a2b3c", "owner": "player0001", "kind": "dog.mutt.tan", "mode": "follow", "name": "Biscuit",
              "home": "", "happiness": 72, "stay": None},
             {"id": "p0000ff", "kind": "cat.tabby.brown", "mode": "stay", "name": "Mittens", "home": "barn",
              "happiness": 74, "stay": [1.3, 0, 10]}]}},
    ]
    for name, ln in [("wrong header", "XX1|a|"), ("too few parts", "PC1|a"), ("too many parts", "PC1|a|b|c"),
                     ("empty owner", "PC1||"), ("owner with nothing safe", "PC1|!!|"), ("empty line", ""),
                     ("too long", "PC1|a|" + "x" * 1020)]:
        c.append({"name": "decode rejects: " + name, "op": "roster.decode", "header": "PC1", "line": ln,
                  "expect": {"ok": False}})
    for name, ln, pets in [
            ("no pets", "PC1|bob|", []),
            ("a short pet is skipped", "PC1|bob|x,y;p1,dog,f,Rex,,50,-", [{"id": "p1", "name": "Rex"}]),
            ("extra fields from a newer writer", "PC1|bob|p1,dog,h,Rex,barn,50,-,extra,more",
             [{"id": "p1", "mode": "home", "home": "barn"}]),
            ("bad happiness falls back to the start value", "PC1|bob|p1,dog,f,Rex,,abc,-", [{"happiness": 70}]),
            ("happiness is clamped", "PC1|bob|p1,dog,f,Rex,,150,-;p2,dog,f,Max,,-5,-",
             [{"happiness": 100}, {"happiness": 0}]),
            ("happiness must be whole", "PC1|bob|p1,dog,f,Rex,,50.5,-", [{"happiness": 70}]),
            ("a bad stay is dropped", "PC1|bob|p1,d,s,A,,50,1:2;p2,d,s,B,,50,1:x:3;p3,d,s,C,,50,1e6:0:0",
             [{"id": "p1", "stay": None}, {"id": "p2", "stay": None}, {"id": "p3", "stay": None}]),
            ("a good stay", "PC1|bob|p1,d,s,A,,50,1.5:2:-3", [{"stay": [1.5, 2, -3]}]),
            ("stay numbers must be plain decimals",
             "PC1|bob|p1,d,s,A,,50,1_0:2:3;p2,d,s,B,,50,0x1p3:0:0;p3,d,s,C,,50,1d:0:0;p4,d,s,D,,50, 1:2:3",
             [{"stay": None}, {"stay": None}, {"stay": None}, {"stay": None}]),
            ("stay numbers: inf is out, short forms are in",
             "PC1|bob|p5,d,s,E,,50,inf:0:0;p6,d,s,F,,50,.5:+2.:1e2;p7,d,s,G,,50,1e:0:0",
             [{"stay": None}, {"stay": [0.5, 2, 100]}, {"stay": None}]),
            ("happiness must be plain ASCII digits", "PC1|bob|p1,d,f,A,,٣٣,-;p2,d,f,B,,+40,-;p3,d,f,C,, 40,-",
             [{"happiness": 70}, {"happiness": 40}, {"happiness": 70}]),
            ("unknown mode letter is follow", "PC1|bob|p1,d,z,A,,50,-", [{"mode": "follow"}]),
            ("pets without an id or a name are skipped", "PC1|bob|,d,f,A,,50,-;p1,d,f,!!!,,50,-;p2,d,f,B,,50,-",
             [{"id": "p2"}]),
            ("names and kinds are cleaned", "PC1|bob|p1,dog mutt,f,Rex!!,barn 2,50,-",
             [{"kind": "dogmutt", "name": "Rex", "home": "barn2"}]),
    ]:
        c.append({"name": "decode: " + name, "op": "roster.decode", "header": "PC1", "line": ln,
                  "expect": {"ok": True, "owner": "bob", "pets": pets}})
    c.append({"name": "decode caps the pet count", "op": "roster.decode", "header": "PC1", "maxPets": 2,
              "line": "PC1|bob|a,,f,A,,50,-;b,,f,B,,50,-;c,,f,C,,50,-",
              "expect": {"ok": True, "owner": "bob", "pets": [{"id": "a"}, {"id": "b"}]}})
    for v, exp in [(1.25, "1.3"), (-1.25, "-1.3"), (-0.04, "0.0"), (0.15, "0.2"), (10, "10.0"), (99999.94, "99999.9"),
                   (0, "0.0"), (-7.66, "-7.7")]:
        c.append({"name": "one decimal %s" % v, "op": "roster.f1", "value": v, "expect": exp})
    for v, exp in [(72.5, 72), (73.5, 74), (-0.5, 0), (99.6, 100), (0.49, 0)]:
        c.append({"name": "round half even %s" % v, "op": "roster.round", "value": v, "expect": exp})
    return c


# ------------------------------------------------------------------ save (12)

def full_pet(**over):
    d = {"id": "p1a2b3c", "owner": "alice", "name": "Biscuit", "kind": "dog.mutt.tan", "mode": "stay",
         "happiness": 81.5, "home": "barn", "stay": [1.5, 0, -2.25], "fedDay": 4, "treatsDay": 4, "treatsToday": 2,
         "petDay": 3, "petsToday": 5, "adoptedDay": 1, "locked": True, "trusted": ["bob"],
         "extra": {"look": "dog.mutt.tan", "rescued": "true"}}
    d.update(over)
    return d


def norm_pet(**over):
    d = {"id": "", "owner": "", "name": "", "kind": "", "mode": "follow", "happiness": 70, "home": "",
         "stay": None, "fedDay": -1, "treatsDay": -1, "treatsToday": 0, "petDay": -1, "petsToday": 0,
         "adoptedDay": 0, "locked": False, "trusted": [], "extra": {}}
    d.update(over)
    return d


def state(pets=None, **over):
    d = {"format": "pet-core", "version": 1, "treats": 0, "lastDay": -1, "pets": pets or []}
    d.update(over)
    return d


def save_cases():
    c = []

    def ok(name, doc, expect_state, options=None):
        d = {"name": name, "op": "save.read", "doc": doc, "expect": {"state": expect_state}}
        if options:
            d["options"] = options
        c.append(d)

    def err(name, code, doc=None, text=None):
        d = {"name": name, "op": "save.read", "expect": {"error": code}}
        if text is not None:
            d["text"] = text
        else:
            d["doc"] = doc
        c.append(d)

    ok("a full save round-trips", state([full_pet()], treats=12, lastDay=4), state([full_pet()], treats=12, lastDay=4))
    ok("version alone is an empty save", {"version": 1}, state())
    ok("format may be missing", {"version": 1, "treats": 3}, state(treats=3))
    err("not JSON", "not_json", text="{oops")
    err("not an object", "not_object", text="[1, 2]")
    err("another program's file", "wrong_format", doc={"format": "other", "version": 1})
    err("no version", "no_version", doc={"pets": []})
    err("version zero", "no_version", doc={"version": 0})
    err("version as text", "no_version", doc={"version": "1"})
    err("a newer version", "too_new", doc={"version": 2, "pets": []})
    ok("treats are clamped high", {"version": 1, "treats": 5000}, state(treats=999))
    ok("treats below -1 become unlimited (-1)", {"version": 1, "treats": -7}, state(treats=-1))
    ok("lastDay below -1 is -1", {"version": 1, "lastDay": -9}, state(lastDay=-1))
    ok("whole numbers round half to even", {"version": 1, "treats": 2.5, "lastDay": 3.5}, state(treats=2, lastDay=4))
    ok("pet values are clamped", {"version": 1, "pets": [
        {"id": "a", "name": "A", "happiness": 140, "treatsToday": 9, "petsToday": -2, "fedDay": -5, "adoptedDay": -1},
        {"id": "b", "name": "B", "happiness": -3},
        {"id": "c", "name": "C"}]},
        state([norm_pet(id="a", name="A", happiness=100, treatsToday=3, petsToday=0, fedDay=-1, adoptedDay=0),
               norm_pet(id="b", name="B", happiness=0), norm_pet(id="c", name="C", happiness=70)]))
    ok("bad pets are skipped, the first of a duplicate id kept", {"version": 1, "pets": [
        {"name": "No id"}, {"id": "a"}, {"id": "b", "name": "!!!"}, 7, "pet", None,
        {"id": "c", "name": "First"}, {"id": "c", "name": "Second"}]},
        state([norm_pet(id="c", name="First")]))
    ok("text fields are cleaned", {"version": 1, "pets": [
        {"id": "p1/../x", "owner": "al ice", "name": "  Rex!! ", "kind": "dog mutt", "home": "barn 1"}]},
        state([norm_pet(id="p1x", owner="alice", name="Rex", kind="dogmutt", home="barn1")]))
    ok("modes are read leniently", {"version": 1, "pets": [
        {"id": "a", "name": "A", "mode": "Following"}, {"id": "b", "name": "B", "mode": "weird"},
        {"id": "c", "name": "C"}, {"id": "d", "name": "D", "mode": "wandering"}]},
        state([norm_pet(id="a", name="A", mode="follow"), norm_pet(id="b", name="B", mode="follow"),
               norm_pet(id="c", name="C", mode="follow"), norm_pet(id="d", name="D", mode="wander")]))
    ok("the mode fallback is an option", {"version": 1, "pets": [{"id": "b", "name": "B", "mode": "weird"}]},
       state([norm_pet(id="b", name="B", mode="wander")]), options={"modeFallback": "wander"})
    ok("stay spots must be three finite numbers", {"version": 1, "pets": [
        {"id": "a", "name": "A", "stay": [1, 2, 3]}, {"id": "b", "name": "B", "stay": [1, 2]},
        {"id": "c", "name": "C", "stay": [1, "x", 3]}, {"id": "d", "name": "D", "stay": [1e6, 0, 0]},
        {"id": "e", "name": "E", "stay": "here"}]},
        state([norm_pet(id="a", name="A", stay=[1, 2, 3]), norm_pet(id="b", name="B"), norm_pet(id="c", name="C"),
               norm_pet(id="d", name="D"), norm_pet(id="e", name="E")]))
    ok("trusted players: cleaned, unique, never the owner", {"version": 1, "pets": [
        {"id": "a", "name": "A", "owner": "alice", "trusted": ["bob", "bob", "alice", "", 5, "c d"]},
        {"id": "b", "name": "B", "trusted": "bob"}]},
        state([norm_pet(id="a", name="A", owner="alice", trusted=["bob", "cd"]), norm_pet(id="b", name="B")]))
    ok("extra keeps string values only", {"version": 1, "pets": [
        {"id": "a", "name": "A", "extra": {"look": "dog.mutt.tan", "rescued": "true", "n": 5, "o": {}}}]},
        state([norm_pet(id="a", name="A", extra={"look": "dog.mutt.tan", "rescued": "true"})]))
    ok("max pets is an option; skipped pets do not count", {"version": 1, "pets": [
        {"id": "x"}, {"id": "a", "name": "A"}, {"id": "b", "name": "B"}, {"id": "c", "name": "C"}]},
        state([norm_pet(id="a", name="A"), norm_pet(id="b", name="B")]), options={"maxPets": 2})
    ok("unknown fields are ignored", {"version": 1, "future": {"x": 1}, "pets": [{"id": "a", "name": "A", "wings": True}]},
       state([norm_pet(id="a", name="A")]))
    ok("pets that is not a list", {"version": 1, "pets": "many"}, state())
    ok("locked must be a boolean", {"version": 1, "pets": [{"id": "a", "name": "A", "locked": "yes"}]},
       state([norm_pet(id="a", name="A", locked=False)]))
    ok("long names are cut on load", {"version": 1, "pets": [{"id": "a", "name": "Bartholomew the Great"}]},
       state([norm_pet(id="a", name="Bartholomew the")]))
    ok("unlimited treats round-trip", {"format": "pet-core", "version": 1, "treats": -1}, state(treats=-1))
    return c


def main():
    os.makedirs(OUT, exist_ok=True)
    counts = {
        "random": write("random", "10", random_cases()),
        "modes": write("modes", "3", mode_cases()),
        "mood": write("mood", "4", mood_cases()),
        "taming": write("taming", "5", taming_cases()),
        "follow": write("follow", "6", follow_cases()),
        "commands": write("commands", "7", command_cases()),
        "access": write("access", "9", access_cases()),
        "naming": write("naming", "8", naming_cases()),
        "ids": write("ids", "2.1", id_cases()),
        "roster": write("roster", "11", roster_cases()),
        "save": write("save", "12", save_cases()),
    }
    print(counts, "total", sum(counts.values()))


if __name__ == "__main__":
    main()
