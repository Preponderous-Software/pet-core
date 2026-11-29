package preponderous.petcore;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.Parameterized;

import java.io.File;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Runs every conformance vector in ../../vectors against the Java client, one JUnit case per vector. */
@RunWith(Parameterized.class)
@SuppressWarnings("unchecked")
public class VectorsTest {
    private static final double TOL = 1e-6;

    private final Map<String, Object> c;

    public VectorsTest(String label, Map<String, Object> c) {
        this.c = c;
    }

    @Parameterized.Parameters(name = "{0}")
    public static Collection<Object[]> cases() throws Exception {
        File dir = new File(System.getProperty("petcore.vectors", "../../vectors"));
        File[] files = dir.listFiles((d, n) -> n.endsWith(".json"));
        if (files == null || files.length == 0) throw new IllegalStateException("no vectors in " + dir.getAbsolutePath());
        Arrays.sort(files);
        List<Object[]> out = new ArrayList<>();
        for (File f : files) {
            Map<String, Object> doc = (Map<String, Object>) PetJson.parse(new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8));
            for (Object o : (List<Object>) doc.get("cases")) {
                Map<String, Object> cs = (Map<String, Object>) o;
                out.add(new Object[]{doc.get("suite") + " / " + cs.get("name"), cs});
            }
        }
        return out;
    }

    // ------------------------------------------------------------------ helpers

    private static double d(Object v) {
        return "NaN".equals(v) ? Double.NaN : (Double) v;
    }

    private static int i(Object v) {
        return (int) (double) (Double) v;
    }

    private static boolean b(Object v) {
        return (Boolean) v;
    }

    private static Map<String, Object> o(Object v) {
        return (Map<String, Object>) v;
    }

    private static List<Object> l(Object v) {
        return (List<Object>) v;
    }

    private static Vec3 v(Object x) {
        List<Object> a = l(x);
        return new Vec3(d(a.get(0)), d(a.get(1)), d(a.get(2)));
    }

    private static List<Object> j(Vec3 x) {
        return new ArrayList<>(Arrays.asList((Object) x.x, x.y, x.z));
    }

    private static PetMode mode(Object v) {
        return PetMode.valueOf(((String) v).toUpperCase(Locale.ROOT));
    }

    private static String snake(Enum<?> e) {
        return e.name().toLowerCase(Locale.ROOT);
    }

    private static List<String> strs(Object v) {
        List<String> r = new ArrayList<>();
        for (Object x : l(v)) r.add((String) x);
        return r;
    }

    private static Map<String, Object> map(Object... kv) {
        Map<String, Object> m = new LinkedHashMap<>();
        for (int k = 0; k < kv.length; k += 2) m.put((String) kv[k], kv[k + 1]);
        return m;
    }

    private static <T> T rules(Class<T> cls, Object over) {
        try {
            T r = cls.getDeclaredConstructor().newInstance();
            if (over == null) return r;
            for (Map.Entry<String, Object> e : o(over).entrySet()) {
                Field f = cls.getField(e.getKey());
                Object val = e.getValue();
                if (f.getType() == int.class) f.setInt(r, i(val));
                else if (f.getType() == double.class) f.setDouble(r, d(val));
                else if (f.getType() == boolean.class) f.setBoolean(r, b(val));
                else if (f.getType() == String[].class) f.set(r, strs(val).toArray(new String[0]));
                else f.set(r, val);
            }
            return r;
        } catch (ReflectiveOperationException ex) {
            throw new AssertionError("bad rules for " + cls.getSimpleName() + ": " + ex);
        }
    }

    private static PetState stateFrom(Object obj) {
        Map<String, Object> doc = map("version", 1.0);
        doc.putAll(o(obj));
        return SaveFormat.read(PetJson.write(doc));
    }

    private static PetRecord petFrom(Object obj) {
        return stateFrom(map("pets", new ArrayList<>(Arrays.asList(obj)))).pets.get(0);
    }

    private static Object stateJson(PetState s) {
        return PetJson.parse(SaveFormat.write(s));
    }

    private static Object petJson(PetRecord p) {
        PetState s = new PetState();
        s.pets.add(p);
        return l(o(stateJson(s)).get("pets")).get(0);
    }

    private static void compare(Object exp, Object act, String path) {
        if (exp instanceof Map) {
            if (!(act instanceof Map)) throw new AssertionError(path + ": expected object, got " + PetJson.write(act));
            for (Map.Entry<String, Object> e : o(exp).entrySet()) {
                Object a = o(act).get(e.getKey());
                if (e.getValue() == null) {
                    if (a != null) throw new AssertionError(path + "." + e.getKey() + ": expected absent, got " + PetJson.write(a));
                    continue;
                }
                if (!o(act).containsKey(e.getKey())) throw new AssertionError(path + "." + e.getKey() + ": missing");
                compare(e.getValue(), a, path + "." + e.getKey());
            }
        } else if (exp instanceof List) {
            if (!(act instanceof List) || l(act).size() != l(exp).size())
                throw new AssertionError(path + ": expected " + PetJson.write(exp) + ", got " + PetJson.write(act));
            for (int k = 0; k < l(exp).size(); k++) compare(l(exp).get(k), l(act).get(k), path + "[" + k + "]");
        } else if (exp instanceof Double) {
            if (!(act instanceof Number)) throw new AssertionError(path + ": expected number " + exp + ", got " + PetJson.write(act));
            double a = ((Number) act).doubleValue();
            if (!(Math.abs((Double) exp - a) <= TOL)) throw new AssertionError(path + ": expected " + exp + ", got " + a);
        } else if (exp == null ? act != null : !exp.equals(act)) {
            throw new AssertionError(path + ": expected " + PetJson.write(exp) + ", got " + PetJson.write(act));
        }
    }

    private void expect(Object act) {
        compare(c.get("expect"), act, "$");
    }

    private Object g(String k) {
        return c.get(k);
    }

    // ------------------------------------------------------------------ the one test

    @Test
    public void vector() {
        String op = (String) c.get("op");
        switch (op) {
            case "random.sequence": {
                Map<String, Object> e = o(g("expect"));
                PetRandom r = new PetRandom(i(g("seed")));
                List<Object> u = new ArrayList<>();
                for (Object ignored : l(e.get("uints"))) u.add((double) r.nextUInt());
                r = new PetRandom(i(g("seed")));
                List<Object> ds = new ArrayList<>();
                for (Object ignored : l(e.get("doubles"))) ds.add(r.nextDouble());
                expect(map("uints", u, "doubles", ds));
                break;
            }
            case "random.ints": {
                PetRandom r = new PetRandom(i(g("seed")));
                List<Object> got = new ArrayList<>();
                for (Object ignored : l(g("expect"))) got.add((double) r.nextInt(i(g("n"))));
                expect(got);
                break;
            }
            case "random.hash3": {
                List<Object> a = l(g("args"));
                expect(PetRandom.hash3(i(a.get(0)), i(a.get(1)), i(a.get(2))));
                break;
            }
            case "mode.parse":
                expect(PetMode.parse((String) g("text"), mode(g("fallback"))).wireName());
                break;
            case "mode.char":
                expect(String.valueOf(mode(g("mode")).wireChar()));
                break;
            case "mode.nextHold":
                expect(PetMode.nextHold(mode(g("mode")), b(g("hasHome"))).wireName());
                break;
            case "mode.effective":
                expect(PetMode.effective(mode(g("mode")), b(g("hasHome"))).wireName());
                break;
            case "mode.set": {
                PetRecord p = petFrom(g("pet"));
                boolean ok = Access.setMode(p, mode(g("mode")), v(g("spot")));
                expect(map("ok", ok, "pet", petJson(p)));
                break;
            }
            case "mode.send": {
                PetRecord p = petFrom(g("pet"));
                Access.sendTo(p, v(g("spot")));
                expect(map("pet", petJson(p)));
                break;
            }
            case "mood.clamp":
                expect(Mood.clamp(d(g("value"))));
                break;
            case "mood.sad":
                expect(Mood.sad(d(g("value")), MoodRules.DEFAULT));
                break;
            case "mood.run":
                moodRun();
                break;
            case "tame.check": {
                Map<String, Object> q = o(g("request"));
                Taming.Request r = new Taming.Request();
                r.tameable = b(q.get("tameable"));
                r.alreadyPet = b(q.get("alreadyPet"));
                r.enabled = b(q.get("enabled"));
                r.petCount = i(q.get("petCount"));
                r.petLimit = i(q.get("petLimit"));
                r.itemsHeld = i(q.get("itemsHeld"));
                r.itemsRequired = i(q.get("itemsRequired"));
                Taming.Check res = Taming.check(r);
                expect(map("result", snake(res), "endsSession", Taming.endsSession(res)));
                break;
            }
            case "tame.attempt": {
                Taming.Outcome t = Taming.attempt(d(g("chance")), d(g("roll")), b(g("cancelAfterFail")));
                expect(map("tamed", t.tamed, "itemsConsumed", t.itemsConsumed, "endSession", t.endSession));
                break;
            }
            case "odds":
                expect(Taming.succeeds(d(g("chance")), d(g("roll"))));
                break;
            case "bond.run":
                bondRun();
                break;
            case "follow.run":
                followRun();
                break;
            case "follow.behind":
                expect(j(FollowController.behindOf(input(o(g("input"))), null)));
                break;
            case "press.run":
                pressRun();
                break;
            case "send.validate": {
                Send.Validation r = Send.validate(v(g("from")), b(g("hit")), v(g("hitPoint")), d(g("normalY")), b(g("sampled")), v(g("navPoint")), null);
                expect(map("result", snake(r.result), "target", j(r.target)));
                break;
            }
            case "send.pick": {
                List<Send.Candidate> list = new ArrayList<>();
                for (Object x : l(g("pets"))) {
                    Map<String, Object> p = o(x);
                    list.add(new Send.Candidate((String) p.get("id"), mode(p.get("mode")), d(p.get("distance"))));
                }
                expect(new ArrayList<Object>(Send.pick(list, b(g("all")))));
                break;
            }
            case "send.spread":
                expect(j(Send.spread(v(g("spot")), i(g("index")), i(g("count")), null)));
                break;
            case "send.lookedAt": {
                List<Vec3> pts = new ArrayList<>();
                for (Object x : l(g("points"))) pts.add(v(x));
                expect((double) Send.lookedAt(v(g("eye")), v(g("forward")), pts, null));
                break;
            }
            case "access.authorize": {
                Access.Command cmd = Access.Command.valueOf(((String) g("command")).toUpperCase(Locale.ROOT));
                expect(snake(Access.authorize(cmd, petFrom(g("pet")), (String) g("player"), rules(Access.Rules.class, g("rules")))));
                break;
            }
            case "access.group":
                expect(snake(Access.groupOf(Access.Command.valueOf(((String) g("command")).toUpperCase(Locale.ROOT)))));
                break;
            case "access.grant": {
                PetRecord p = petFrom(g("pet"));
                boolean ch = Access.grant(p, (String) g("player"));
                expect(map("changed", ch, "pet", petJson(p)));
                break;
            }
            case "access.revoke": {
                PetRecord p = petFrom(g("pet"));
                boolean ch = Access.revoke(p, (String) g("player"));
                expect(map("changed", ch, "pet", petJson(p)));
                break;
            }
            case "access.transfer": {
                PetRecord p = petFrom(g("pet"));
                Access.TransferResult r = Access.transfer(p, (String) g("from"), (String) g("to"), i(g("recipientCount")), i(g("recipientLimit")));
                expect(map("result", snake(r), "pet", petJson(p)));
                break;
            }
            case "access.ownedBy": {
                List<PetRecord> pets = new ArrayList<>();
                for (Object x : l(g("pets"))) pets.add(petFrom(x));
                expect(new ArrayList<Object>(Access.ownedBy(pets, (String) g("owner"))));
                break;
            }
            case "name.clean":
                expect(Naming.clean((String) g("raw"), rules(Naming.Rules.class, g("rules"))));
                break;
            case "name.validate": {
                Naming.Validation r = Naming.validate((String) g("raw"), strs(g("taken")), rules(Naming.Rules.class, g("rules")));
                expect(map("result", snake(r.result), "name", r.name));
                break;
            }
            case "name.default":
                expect(Naming.defaultName((String) g("owner"), rules(Naming.Rules.class, g("rules"))));
                break;
            case "name.suggest":
                expect(new ArrayList<Object>(Naming.suggest(strs(g("pool")), i(g("count")), i(g("seed")), strs(g("taken")))));
                break;
            case "id.safe":
                expect(Ids.safe((String) g("raw")));
                break;
            case "id.field":
                expect(Ids.field((String) g("raw")));
                break;
            case "id.new":
                expect(Ids.newId(new PetRandom(i(g("seed"))), strs(g("taken"))));
                break;
            case "roster.encode": {
                List<PetRecord> pets = new ArrayList<>();
                for (Object x : l(g("pets"))) pets.add(petFrom(x));
                int max = c.containsKey("maxPets") ? i(g("maxPets")) : Roster.DEFAULT_MAX_PETS;
                expect(Roster.encode((String) g("header"), (String) g("owner"), pets, max));
                break;
            }
            case "roster.decode": {
                int max = c.containsKey("maxPets") ? i(g("maxPets")) : Roster.DEFAULT_MAX_PETS;
                Roster.Decoded r = Roster.decode((String) g("header"), (String) g("line"), max);
                if (r == null) {
                    expect(map("ok", false));
                    break;
                }
                List<Object> pl = new ArrayList<>();
                for (PetRecord p : r.pets) pl.add(petJson(p));
                expect(map("ok", true, "owner", r.owner, "pets", pl));
                break;
            }
            case "roster.f1":
                expect(Roster.f1(d(g("value"))));
                break;
            case "roster.round":
                expect((double) Roster.roundHalfEven(d(g("value"))));
                break;
            case "save.read":
                saveRead();
                break;
            default:
                throw new AssertionError("no runner for op " + op);
        }
    }

    private void moodRun() {
        MoodRules r = rules(MoodRules.class, g("rules"));
        PetState s = stateFrom(g("state"));
        int k = 0;
        for (Object x : l(g("steps"))) {
            Map<String, Object> st = o(x);
            String act = (String) st.get("do");
            PetRecord p = st.containsKey("pet") ? s.get((String) st.get("pet")) : null;
            Object got;
            switch (act) {
                case "pat": got = Mood.pat(p, i(st.get("today")), r); break;
                case "feed": got = snake(Mood.feed(s, p, i(st.get("today")), r)); break;
                case "advance": got = (double) Mood.advanceTo(s, i(st.get("today")), r); break;
                case "hungry": got = Mood.hungry(p, i(st.get("today"))); break;
                case "wantsTreat": got = Mood.wantsTreat(p, i(st.get("today")), r); break;
                case "check": got = stateJson(s); break;
                default: throw new AssertionError("unknown step " + act);
            }
            compare(st.get("expect"), got, "step " + (k++) + " (" + act + ")");
        }
    }

    private void bondRun() {
        Bond bond = new Bond(rules(BondRules.class, g("rules")));
        int k = 0;
        for (Object x : l(g("steps"))) {
            Map<String, Object> st = o(x);
            String act = (String) st.get("do");
            Object got;
            switch (act) {
                case "feed": got = snake(bond.feed(d(st.get("now")), st.containsKey("roll") ? d(st.get("roll")) : 0)); break;
                case "trust": got = bond.trust(d(st.get("now"))); break;
                case "keepAway": got = bond.keepAway(d(st.get("now"))); break;
                case "remembers": got = bond.remembers(d(st.get("now"))); break;
                case "feeds": got = (double) bond.feeds(); break;
                default: throw new AssertionError("unknown step " + act);
            }
            compare(st.get("expect"), got, "step " + (k++) + " (" + act + ")");
        }
    }

    private static FollowController.Input input(Map<String, Object> m) {
        FollowController.Input in = new FollowController.Input();
        in.mode = mode(m.get("mode"));
        in.pet = v(m.get("pet"));
        in.owner = v(m.get("owner"));
        in.ownerForward = v(m.get("ownerForward"));
        in.ownerSpeed = d(m.get("ownerSpeed"));
        in.ownerInVehicle = b(m.get("ownerInVehicle"));
        in.hasHome = b(m.get("hasHome"));
        in.home = v(m.get("home"));
        in.hasStay = b(m.get("hasStay"));
        in.stay = v(m.get("stay"));
        in.followDistance = d(m.get("followDistance"));
        in.homeWhenAway = b(m.get("homeWhenAway"));
        in.pathBroken = b(m.get("pathBroken"));
        in.night = b(m.get("night"));
        return in;
    }

    private void followRun() {
        FollowController ctl = new FollowController(i(g("seed")), rules(FollowRules.class, g("rules")));
        int k = 0;
        for (Object x : l(g("steps"))) {
            Map<String, Object> st = o(x);
            if ("recall".equals(st.get("do"))) {
                ctl.recall();
                k++;
                continue;
            }
            Map<String, Object> merged = new LinkedHashMap<>(o(g("base")));
            merged.putAll(o(st.get("input")));
            FollowController.Input in = input(merged);
            int repeat = st.containsKey("repeat") ? i(st.get("repeat")) : 1;
            for (int t = 0; t < repeat; t++) {
                FollowController.Decision dec = ctl.tick(in, d(st.get("dt")));
                Map<String, Object> exp = new LinkedHashMap<>(o(st.get("expect")));
                Object within = exp.remove("targetWithin");
                String where = "step " + k + " tick " + t;
                compare(exp, map("act", snake(dec.act), "pose", snake(dec.pose), "target", j(dec.target), "speed", dec.speed,
                        "reason", dec.reason, "awayAtHome", ctl.awayAtHome()), where);
                if (within != null) {
                    double rr = Vec3.flatDistance(dec.target, v(o(within).get("centre")));
                    if (rr < d(o(within).get("min")) - TOL || rr > d(o(within).get("max")) + TOL)
                        throw new AssertionError(where + ": target " + rr + " m from centre");
                }
            }
            k++;
        }
    }

    private void pressRun() {
        HoldPress p = new HoldPress();
        int k = 0;
        for (Object x : l(g("steps"))) {
            Map<String, Object> st = o(x);
            String act = (String) st.get("do");
            Object got;
            switch (act) {
                case "rules": p = new HoldPress(rules(HoldPress.Rules.class, st.get("rules"))); k++; continue;
                case "start": p.start((String) st.get("id"), d(st.get("now"))); k++; continue;
                case "cancel": p.cancel(); k++; continue;
                case "tick": got = snake(p.tick(d(st.get("now")), b(st.get("keyDown")), b(st.get("onPet")))); break;
                case "fill": got = p.fill(d(st.get("now"))); break;
                case "active": got = p.active(); break;
                case "id": got = p.id(); break;
                default: throw new AssertionError("unknown step " + act);
            }
            compare(st.get("expect"), got, "step " + (k++) + " (" + act + ")");
        }
    }

    private void saveRead() {
        String text = c.containsKey("text") ? (String) g("text") : PetJson.write(g("doc"));
        Map<String, Object> opt = (Map<String, Object>) g("options");
        SaveFormat.Options opts = new SaveFormat.Options();
        if (opt != null && opt.containsKey("maxPets")) opts.maxPets = i(opt.get("maxPets"));
        if (opt != null && opt.containsKey("modeFallback")) opts.modeFallback = mode(opt.get("modeFallback"));
        PetState s;
        try {
            s = SaveFormat.read(text, opts);
        } catch (SaveFormat.FormatException e) {
            expect(map("error", e.code));
            return;
        }
        if (o(g("expect")).containsKey("error")) throw new AssertionError("expected error " + o(g("expect")).get("error") + ", loaded fine");
        String written = SaveFormat.write(s);
        expect(map("state", PetJson.parse(written)));
        compare(PetJson.parse(written), PetJson.parse(SaveFormat.write(SaveFormat.read(written, opts))), "round-trip");
    }
}
