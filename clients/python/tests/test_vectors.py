"""Runs every conformance vector in ../../vectors against the Python client.

    python3 -m pytest clients/python/tests      (or)      python3 clients/python/tests/test_vectors.py
"""

import glob
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pet_core as pc  # noqa: E402
from pet_core import commands as cmd  # noqa: E402
from pet_core import follow as fol  # noqa: E402

VECTORS = os.path.join(HERE, "..", "..", "..", "vectors")
TOL = 1e-6


def snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def with_rules(cls, over):
    r = cls()
    for k, v in (over or {}).items():
        attr = snake(k)
        if not hasattr(r, attr):
            raise KeyError("unknown rule %s for %s" % (k, cls.__name__))
        setattr(r, attr, tuple(v) if isinstance(v, list) else v)
    return r


def vec(a):
    return pc.Vec3(float(a[0]), float(a[1]), float(a[2]))


def num(v):
    return float("nan") if v == "NaN" else float(v)


def state_from(obj):
    doc = {"version": 1}
    doc.update(obj)
    return pc.read_save(json.dumps(doc))


def pet_from(obj):
    return state_from({"pets": [obj]}).pets[0]


def state_json(s):
    return json.loads(pc.write_save(s))


def pet_json(p):
    return state_json(pc.PetState(pets=[p]))["pets"][0]


def compare(exp, act, path="$"):
    if isinstance(exp, dict):
        assert isinstance(act, dict), "%s: expected object, got %r" % (path, act)
        for k, v in exp.items():
            if v is None:
                assert act.get(k) is None, "%s.%s: expected absent, got %r" % (path, k, act.get(k))
            else:
                assert k in act, "%s.%s: missing" % (path, k)
                compare(v, act[k], path + "." + k)
    elif isinstance(exp, list):
        assert isinstance(act, list) and len(act) == len(exp), "%s: expected %r, got %r" % (path, exp, act)
        for i, (e, a) in enumerate(zip(exp, act)):
            compare(e, a, "%s[%d]" % (path, i))
    elif isinstance(exp, bool) or exp is None or isinstance(exp, str):
        assert exp == act, "%s: expected %r, got %r" % (path, exp, act)
    else:
        assert isinstance(act, (int, float)) and not isinstance(act, bool), "%s: expected number, got %r" % (path, act)
        assert abs(exp - act) <= TOL, "%s: expected %r, got %r" % (path, exp, act)


# ------------------------------------------------------------------ ops

def op_random_sequence(c):
    r = pc.PetRandom(c["seed"])
    uints = [r.next_uint() for _ in c["expect"]["uints"]]
    r = pc.PetRandom(c["seed"])
    doubles = [r.next_double() for _ in c["expect"]["doubles"]]
    compare(c["expect"], {"uints": uints, "doubles": doubles})


def op_random_ints(c):
    r = pc.PetRandom(c["seed"])
    compare(c["expect"], [r.next_int(c["n"]) for _ in c["expect"]])


def op_random_hash3(c):
    compare(c["expect"], pc.PetRandom.hash3(*c["args"]))


def mode(s):
    return pc.PetMode(s)


def op_mode_parse(c):
    compare(c["expect"], pc.parse_mode(c["text"], mode(c["fallback"])).value)


def op_mode_char(c):
    compare(c["expect"], pc.mode_char(mode(c["mode"])))


def op_mode_next_hold(c):
    compare(c["expect"], pc.next_hold_mode(mode(c["mode"]), c["hasHome"]).value)


def op_mode_effective(c):
    compare(c["expect"], pc.effective_mode(mode(c["mode"]), c["hasHome"]).value)


def op_mode_set(c):
    p = pet_from(c["pet"])
    ok = pc.set_mode(p, mode(c["mode"]), vec(c["spot"]))
    compare(c["expect"], {"ok": ok, "pet": pet_json(p)})


def op_mode_send(c):
    p = pet_from(c["pet"])
    pc.send_to(p, vec(c["spot"]))
    compare(c["expect"], {"pet": pet_json(p)})


def op_mood_clamp(c):
    compare(c["expect"], pc.clamp_mood(num(c["value"])))


def op_mood_sad(c):
    compare(c["expect"], pc.sad(c["value"]))


def op_mood_run(c):
    rules = with_rules(pc.MoodRules, c.get("rules"))
    s = state_from(c["state"])
    for i, st in enumerate(c["steps"]):
        do = st["do"]
        p = s.get(st["pet"]) if "pet" in st else None
        if do == "pat":
            got = pc.pat(p, st["today"], rules)
        elif do == "feed":
            got = pc.feed(s, p, st["today"], rules)
        elif do == "advance":
            got = pc.advance_to(s, st["today"], rules)
        elif do == "hungry":
            got = pc.hungry(p, st["today"])
        elif do == "wantsTreat":
            got = pc.wants_treat(p, st["today"], rules)
        elif do == "check":
            got = state_json(s)
        else:
            raise KeyError(do)
        compare(st["expect"], got, "step %d (%s)" % (i, do))


def op_tame_check(c):
    q = c["request"]
    res = pc.tame_check(q["tameable"], q["alreadyPet"], q["enabled"], q["petCount"], q["petLimit"],
                        q["itemsHeld"], q["itemsRequired"])
    compare(c["expect"], {"result": res, "endsSession": pc.tame_ends_session(res)})


def op_tame_attempt(c):
    compare(c["expect"], pc.tame_attempt(c["chance"], c["roll"], c["cancelAfterFail"]))


def op_odds(c):
    compare(c["expect"], pc.odds_succeeds(c["chance"], c["roll"]))


def op_bond_run(c):
    b = pc.Bond(with_rules(pc.BondRules, c.get("rules")))
    for i, st in enumerate(c["steps"]):
        do = st["do"]
        if do == "feed":
            got = b.feed(st["now"], st.get("roll", 0.0))
        elif do == "trust":
            got = b.trust(st["now"])
        elif do == "keepAway":
            got = b.keep_away(st["now"])
        elif do == "remembers":
            got = b.remembers(st["now"])
        elif do == "feeds":
            got = b.feeds
        else:
            raise KeyError(do)
        compare(st["expect"], got, "step %d (%s)" % (i, do))


def follow_input(d):
    return fol.FollowInput(
        mode=mode(d["mode"]), pet=vec(d["pet"]), owner=vec(d["owner"]), owner_forward=vec(d["ownerForward"]),
        owner_speed=float(d["ownerSpeed"]), owner_in_vehicle=d["ownerInVehicle"], has_home=d["hasHome"],
        home=vec(d["home"]), has_stay=d["hasStay"], stay=vec(d["stay"]), follow_distance=float(d["followDistance"]),
        home_when_away=d["homeWhenAway"], path_broken=d["pathBroken"], night=d["night"])


def check_decision(exp, d, ctl, where):
    exp = dict(exp)
    within = exp.pop("targetWithin", None)
    got = {"act": d.act, "pose": d.pose, "target": [d.target.x, d.target.y, d.target.z], "speed": d.speed,
           "reason": d.reason, "awayAtHome": ctl.away_at_home}
    compare(exp, got, where)
    if within:
        r = pc.flat_distance(d.target, vec(within["centre"]))
        assert within["min"] - TOL <= r <= within["max"] + TOL, "%s: target %.3f m from centre" % (where, r)


def op_follow_run(c):
    ctl = fol.FollowController(c["seed"], with_rules(fol.FollowRules, c.get("rules")))
    for i, st in enumerate(c["steps"]):
        if st.get("do") == "recall":
            ctl.recall()
            continue
        d = dict(c["base"])
        d.update(st["input"])
        inp = follow_input(d)
        for k in range(st.get("repeat", 1)):
            dec = ctl.tick(inp, float(st["dt"]))
            check_decision(st["expect"], dec, ctl, "step %d tick %d" % (i, k))


def op_follow_behind(c):
    b = fol.behind_of(follow_input(c["input"]))
    compare(c["expect"], [b.x, b.y, b.z])


def op_press_run(c):
    p = cmd.HoldPress()
    for i, st in enumerate(c["steps"]):
        do = st["do"]
        got = None
        if do == "rules":
            p = cmd.HoldPress(with_rules(cmd.PressRules, st["rules"]))
            continue
        if do == "start":
            p.start(st["id"], st["now"])
            continue
        if do == "cancel":
            p.cancel()
            continue
        if do == "tick":
            got = p.tick(st["now"], st["keyDown"], st["onPet"])
        elif do == "fill":
            got = p.fill(st["now"])
        elif do == "active":
            got = p.active
        elif do == "id":
            got = p.id
        else:
            raise KeyError(do)
        compare(st["expect"], got, "step %d (%s)" % (i, do))


def op_send_validate(c):
    res, target = cmd.validate_send(vec(c["from"]), c["hit"], vec(c["hitPoint"]), c["normalY"], c["sampled"],
                                    vec(c["navPoint"]))
    compare(c["expect"], {"result": res, "target": [target.x, target.y, target.z]})


def op_send_pick(c):
    cands = [(p["id"], mode(p["mode"]), float(p["distance"])) for p in c["pets"]]
    compare(c["expect"], cmd.pick_send(cands, c["all"]))


def op_send_spread(c):
    v = cmd.spread(vec(c["spot"]), c["index"], c["count"])
    compare(c["expect"], [v.x, v.y, v.z])


def op_send_looked_at(c):
    compare(c["expect"], cmd.looked_at(vec(c["eye"]), vec(c["forward"]), [vec(p) for p in c["points"]]))


def op_access_authorize(c):
    rules = c.get("rules") or {}
    compare(c["expect"], pc.authorize(c["command"], pet_from(c["pet"]), c["player"],
                                      rules.get("trustedCanOrder", False)))


def op_access_group(c):
    compare(c["expect"], pc.command_group(c["command"]))


def op_access_grant(c):
    p = pet_from(c["pet"])
    compare(c["expect"], {"changed": pc.grant(p, c["player"]), "pet": pet_json(p)})


def op_access_revoke(c):
    p = pet_from(c["pet"])
    compare(c["expect"], {"changed": pc.revoke(p, c["player"]), "pet": pet_json(p)})


def op_access_transfer(c):
    p = pet_from(c["pet"])
    res = pc.transfer(p, c["from"], c["to"], c["recipientCount"], c["recipientLimit"])
    compare(c["expect"], {"result": res, "pet": pet_json(p)})


def op_access_owned_by(c):
    compare(c["expect"], pc.owned_by([pet_from(p) for p in c["pets"]], c["owner"]))


def name_rules(c):
    return with_rules(pc.NameRules, c.get("rules"))


def op_name_clean(c):
    compare(c["expect"], pc.clean_name(c["raw"], name_rules(c)))


def op_name_validate(c):
    res, name = pc.validate_name(c["raw"], c["taken"], name_rules(c))
    compare(c["expect"], {"result": res, "name": name})


def op_name_default(c):
    compare(c["expect"], pc.default_name(c["owner"], name_rules(c)))


def op_name_suggest(c):
    compare(c["expect"], pc.suggest_names(c["pool"], c["count"], c["seed"], c["taken"]))


def op_id_safe(c):
    compare(c["expect"], pc.safe_id(c["raw"]))


def op_id_field(c):
    compare(c["expect"], pc.field_text(c["raw"]))


def op_id_new(c):
    compare(c["expect"], pc.new_id(pc.PetRandom(c["seed"]), c["taken"]))


def op_roster_encode(c):
    pets = [pet_from(p) for p in c["pets"]]
    compare(c["expect"], pc.encode_roster(c["header"], c["owner"], pets, c.get("maxPets", 4)))


def op_roster_decode(c):
    got = pc.decode_roster(c["header"], c["line"], c.get("maxPets", 4))
    if got is None:
        compare(c["expect"], {"ok": False})
        return
    owner, pets = got
    compare(c["expect"], {"ok": True, "owner": owner, "pets": [pet_json(p) for p in pets]})


def op_roster_f1(c):
    compare(c["expect"], pc.f1(c["value"]))


def op_roster_round(c):
    compare(c["expect"], pc.round_half_even(c["value"]))


def op_save_read(c):
    text = c["text"] if "text" in c else json.dumps(c["doc"])
    o = c.get("options") or {}
    opts = pc.LoadOptions(max_pets=o.get("maxPets", 64), mode_fallback=mode(o.get("modeFallback", "follow")))
    try:
        s = pc.read_save(text, opts)
    except pc.SaveFormatError as e:
        compare(c["expect"], {"error": e.code})
        return
    assert "error" not in c["expect"], "expected error %s, loaded fine" % c["expect"].get("error")
    written = pc.write_save(s)
    compare(c["expect"], {"state": json.loads(written)})
    # a written save reads back to the same thing
    again = pc.write_save(pc.read_save(written, opts))
    compare(json.loads(written), json.loads(again), "round-trip")


OPS = {name[3:].replace("_", "."): fn for name, fn in globals().items() if name.startswith("op_")}
# op names use camelCase after the dot (mode.nextHold, send.lookedAt, access.ownedBy)
OPS = {re.sub(r"\.([a-z]+)\.([a-z])", lambda m: "." + m.group(1) + m.group(2).upper(), k)
       if k.count(".") > 1 else k: v for k, v in OPS.items()}


def load_cases():
    for path in sorted(glob.glob(os.path.join(VECTORS, "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for case in doc["cases"]:
            yield doc["suite"], case


def run_case(case):
    fn = OPS.get(case["op"])
    if fn is None:
        raise KeyError("no runner for op " + case["op"])
    fn(case)


def test_all_vectors():
    failures = main(quiet=True)
    assert failures == 0


def main(quiet=False):
    passed = failed = 0
    for suite, case in load_cases():
        try:
            run_case(case)
            passed += 1
        except Exception as e:  # noqa: BLE001 - report every failure, not just the first
            failed += 1
            print("FAIL %s / %s: %s" % (suite, case["name"], e))
    if not quiet or failed:
        print("%d passed, %d failed" % (passed, failed))
    return failed


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
