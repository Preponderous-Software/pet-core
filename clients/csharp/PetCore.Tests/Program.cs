using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using PetCore;

namespace PetCore.Tests
{
    /// <summary>Runs every conformance vector against the C# client. Exit code 0 = all passed.</summary>
    internal static class Program
    {
        private const double Tol = 1e-6;
        private static readonly Dictionary<string, Action<Dictionary<string, object>>> Ops =
            new Dictionary<string, Action<Dictionary<string, object>>>();

        private static int Main(string[] args)
        {
            string dir = args.Length > 0 ? args[0] : FindVectors();
            Register();
            int passed = 0, failed = 0;
            var files = new List<string>(Directory.GetFiles(dir, "*.json"));
            files.Sort(StringComparer.Ordinal);
            foreach (string file in files)
            {
                var doc = (Dictionary<string, object>)PetJson.Parse(File.ReadAllText(file, Encoding.UTF8));
                string suite = (string)doc["suite"];
                foreach (object o in (List<object>)doc["cases"])
                {
                    var c = (Dictionary<string, object>)o;
                    try
                    {
                        string op = (string)c["op"];
                        if (!Ops.TryGetValue(op, out var fn)) throw new Exception("no runner for op " + op);
                        fn(c);
                        passed++;
                    }
                    catch (Exception e)
                    {
                        failed++;
                        Console.WriteLine($"FAIL {suite} / {c["name"]}: {e.Message}");
                    }
                }
            }
            Console.WriteLine($"{passed} passed, {failed} failed");
            return failed == 0 ? 0 : 1;
        }

        private static string FindVectors()
        {
            string d = AppContext.BaseDirectory;
            while (d != null)
            {
                string v = Path.Combine(d, "vectors");
                if (Directory.Exists(v) && File.Exists(Path.Combine(v, "follow.json"))) return v;
                d = Path.GetDirectoryName(d.TrimEnd(Path.DirectorySeparatorChar));
            }
            throw new Exception("vectors/ not found; pass its path as the first argument");
        }

        // ------------------------------------------------------------------ helpers

        private static object G(Dictionary<string, object> c, string k) => c.TryGetValue(k, out object v) ? v : null;
        private static double D(object v) => v is string s && s == "NaN" ? double.NaN : (double)v;
        private static int I(object v) => (int)(double)v;
        private static bool B(object v) => (bool)v;
        private static string S(object v) => (string)v;
        private static Dictionary<string, object> O(object v) => (Dictionary<string, object>)v;
        private static List<object> L(object v) => (List<object>)v;
        private static Vec3 V(object v) { var a = L(v); return new Vec3(D(a[0]), D(a[1]), D(a[2])); }
        private static List<object> J(Vec3 v) => new List<object> { v.X, v.Y, v.Z };
        private static PetMode M(object v) => PetModes.Parse(S(v), (PetMode)(-1)) is PetMode m && (int)m >= 0 ? m : throw new Exception("bad mode " + v);

        private static List<string> Strs(object v)
        {
            var r = new List<string>();
            foreach (object o in L(v)) r.Add(S(o));
            return r;
        }

        /// <summary>PascalCase enum name to the vectors' snake_case.</summary>
        private static string Snake(object e)
        {
            string s = e.ToString();
            var sb = new StringBuilder();
            for (int i = 0; i < s.Length; i++)
            {
                if (char.IsUpper(s[i]) && i > 0) sb.Append('_');
                sb.Append(char.ToLowerInvariant(s[i]));
            }
            return sb.ToString();
        }

        private static T Rules<T>(object over) where T : new()
        {
            var r = new T();
            if (over == null) return r;
            foreach (var kv in O(over))
            {
                FieldInfo f = typeof(T).GetField(kv.Key, BindingFlags.Public | BindingFlags.Instance | BindingFlags.IgnoreCase)
                              ?? throw new Exception($"unknown rule {kv.Key} for {typeof(T).Name}");
                object v = kv.Value;
                if (f.FieldType == typeof(int)) f.SetValue(r, I(v));
                else if (f.FieldType == typeof(double)) f.SetValue(r, D(v));
                else if (f.FieldType == typeof(string[])) f.SetValue(r, Strs(v).ToArray());
                else f.SetValue(r, v);
            }
            return r;
        }

        private static PetState StateFrom(object obj)
        {
            var doc = new Dictionary<string, object> { ["version"] = 1.0 };
            foreach (var kv in O(obj)) doc[kv.Key] = kv.Value;
            return SaveFormat.Read(PetJson.Write(doc));
        }

        private static PetRecord PetFrom(object obj) =>
            StateFrom(new Dictionary<string, object> { ["pets"] = new List<object> { obj } }).Pets[0];

        private static object StateJson(PetState s) => PetJson.Parse(SaveFormat.Write(s));

        private static object PetJsonOf(PetRecord p)
        {
            var s = new PetState();
            s.Pets.Add(p);
            return L(O(StateJson(s))["pets"])[0];
        }

        private static void Compare(object exp, object act, string path = "$")
        {
            switch (exp)
            {
                case Dictionary<string, object> eo:
                    if (!(act is Dictionary<string, object> ao)) throw new Exception($"{path}: expected object, got {Show(act)}");
                    foreach (var kv in eo)
                    {
                        object a = G(ao, kv.Key);
                        if (kv.Value == null)
                        {
                            if (a != null) throw new Exception($"{path}.{kv.Key}: expected absent, got {Show(a)}");
                            continue;
                        }
                        if (!ao.ContainsKey(kv.Key)) throw new Exception($"{path}.{kv.Key}: missing");
                        Compare(kv.Value, a, path + "." + kv.Key);
                    }
                    break;
                case List<object> el:
                    if (!(act is List<object> al) || al.Count != el.Count) throw new Exception($"{path}: expected {Show(exp)}, got {Show(act)}");
                    for (int i = 0; i < el.Count; i++) Compare(el[i], al[i], $"{path}[{i}]");
                    break;
                case double ed:
                    double ad = act is double x ? x : act is int n ? n : throw new Exception($"{path}: expected number {ed}, got {Show(act)}");
                    if (!(Math.Abs(ed - ad) <= Tol)) throw new Exception($"{path}: expected {ed}, got {ad}");
                    break;
                default:
                    if (!Equals(exp, act)) throw new Exception($"{path}: expected {Show(exp)}, got {Show(act)}");
                    break;
            }
        }

        private static string Show(object o) => o == null ? "null" : o is string s ? "\"" + s + "\"" : PetJson.Write(o);

        private static List<object> Nums(IEnumerable<double> xs)
        {
            var r = new List<object>();
            foreach (double x in xs) r.Add(x);
            return r;
        }

        private static List<object> Objs(IEnumerable<string> xs)
        {
            var r = new List<object>();
            foreach (string x in xs) r.Add(x);
            return r;
        }

        // ------------------------------------------------------------------ ops

        private static void Register()
        {
            Ops["random.sequence"] = c =>
            {
                var e = O(c["expect"]);
                var r = new PetRandom(I(c["seed"]));
                var u = new List<double>();
                foreach (object _ in L(e["uints"])) u.Add(r.NextUInt());
                r = new PetRandom(I(c["seed"]));
                var d = new List<double>();
                foreach (object _ in L(e["doubles"])) d.Add(r.NextDouble());
                Compare(e, new Dictionary<string, object> { ["uints"] = Nums(u), ["doubles"] = Nums(d) });
            };
            Ops["random.ints"] = c =>
            {
                var r = new PetRandom(I(c["seed"]));
                var got = new List<double>();
                foreach (object _ in L(c["expect"])) got.Add(r.NextInt(I(c["n"])));
                Compare(c["expect"], Nums(got));
            };
            Ops["random.hash3"] = c =>
            {
                var a = L(c["args"]);
                Compare(c["expect"], PetRandom.Hash3(I(a[0]), I(a[1]), I(a[2])));
            };

            Ops["mode.parse"] = c => Compare(c["expect"], PetModes.Name(PetModes.Parse(S(G(c, "text")), M(c["fallback"]))));
            Ops["mode.char"] = c => Compare(c["expect"], PetModes.Char(M(c["mode"])).ToString());
            Ops["mode.nextHold"] = c => Compare(c["expect"], PetModes.Name(PetModes.NextHold(M(c["mode"]), B(c["hasHome"]))));
            Ops["mode.effective"] = c => Compare(c["expect"], PetModes.Name(PetModes.Effective(M(c["mode"]), B(c["hasHome"]))));
            Ops["mode.set"] = c =>
            {
                PetRecord p = PetFrom(c["pet"]);
                bool ok = Orders.SetMode(p, M(c["mode"]), V(c["spot"]));
                Compare(c["expect"], new Dictionary<string, object> { ["ok"] = ok, ["pet"] = PetJsonOf(p) });
            };
            Ops["mode.send"] = c =>
            {
                PetRecord p = PetFrom(c["pet"]);
                Orders.SendTo(p, V(c["spot"]));
                Compare(c["expect"], new Dictionary<string, object> { ["pet"] = PetJsonOf(p) });
            };

            Ops["mood.clamp"] = c => Compare(c["expect"], Mood.Clamp(D(c["value"])));
            Ops["mood.sad"] = c => Compare(c["expect"], Mood.Sad(D(c["value"])));
            Ops["mood.run"] = c =>
            {
                var rules = Rules<MoodRules>(G(c, "rules"));
                PetState s = StateFrom(c["state"]);
                int i = 0;
                foreach (object o in L(c["steps"]))
                {
                    var st = O(o);
                    string act = S(st["do"]);
                    PetRecord p = st.ContainsKey("pet") ? s.Get(S(st["pet"])) : null;
                    object got;
                    switch (act)
                    {
                        case "pat": got = Mood.Pet(p, I(st["today"]), rules); break;
                        case "feed": got = Snake(Mood.Feed(s, p, I(st["today"]), rules)); break;
                        case "advance": got = (double)Mood.AdvanceTo(s, I(st["today"]), rules); break;
                        case "hungry": got = Mood.Hungry(p, I(st["today"])); break;
                        case "wantsTreat": got = Mood.WantsTreat(p, I(st["today"]), rules); break;
                        case "check": got = StateJson(s); break;
                        default: throw new Exception("unknown step " + act);
                    }
                    Compare(st["expect"], got, $"step {i++} ({act})");
                }
            };

            Ops["tame.check"] = c =>
            {
                var q = O(c["request"]);
                TameCheck r = Taming.Check(new TameRequest
                {
                    Tameable = B(q["tameable"]), AlreadyPet = B(q["alreadyPet"]), Enabled = B(q["enabled"]),
                    PetCount = I(q["petCount"]), PetLimit = I(q["petLimit"]), ItemsHeld = I(q["itemsHeld"]), ItemsRequired = I(q["itemsRequired"]),
                });
                Compare(c["expect"], new Dictionary<string, object> { ["result"] = Snake(r), ["endsSession"] = Taming.EndsSession(r) });
            };
            Ops["tame.attempt"] = c =>
            {
                TameOutcome t = Taming.Attempt(D(c["chance"]), D(c["roll"]), B(c["cancelAfterFail"]));
                Compare(c["expect"], new Dictionary<string, object> { ["tamed"] = t.Tamed, ["itemsConsumed"] = t.ItemsConsumed, ["endSession"] = t.EndSession });
            };
            Ops["odds"] = c => Compare(c["expect"], Odds.Succeeds(D(c["chance"]), D(c["roll"])));
            Ops["bond.run"] = c =>
            {
                var b = new Bond(Rules<BondRules>(G(c, "rules")));
                int i = 0;
                foreach (object o in L(c["steps"]))
                {
                    var st = O(o);
                    string act = S(st["do"]);
                    object got;
                    switch (act)
                    {
                        case "feed": got = Snake(b.Feed(D(st["now"]), st.ContainsKey("roll") ? D(st["roll"]) : 0)); break;
                        case "trust": got = b.Trust(D(st["now"])); break;
                        case "keepAway": got = b.KeepAway(D(st["now"])); break;
                        case "remembers": got = b.Remembers(D(st["now"])); break;
                        case "feeds": got = (double)b.Feeds; break;
                        default: throw new Exception("unknown step " + act);
                    }
                    Compare(st["expect"], got, $"step {i++} ({act})");
                }
            };

            Ops["follow.run"] = c =>
            {
                var ctl = new FollowController(I(c["seed"]), Rules<FollowRules>(G(c, "rules")));
                int i = 0;
                foreach (object o in L(c["steps"]))
                {
                    var st = O(o);
                    if (G(st, "do") is string d && d == "recall")
                    {
                        ctl.Recall();
                        i++;
                        continue;
                    }
                    var merged = new Dictionary<string, object>(O(c["base"]));
                    foreach (var kv in O(st["input"])) merged[kv.Key] = kv.Value;
                    FollowInput inp = Input(merged);
                    int repeat = st.ContainsKey("repeat") ? I(st["repeat"]) : 1;
                    for (int k = 0; k < repeat; k++)
                    {
                        FollowDecision dec = ctl.Tick(inp, D(st["dt"]));
                        CheckDecision(O(st["expect"]), dec, ctl, $"step {i} tick {k}");
                    }
                    i++;
                }
            };
            Ops["follow.behind"] = c => Compare(c["expect"], J(FollowController.BehindOf(Input(O(c["input"])))));

            Ops["press.run"] = c =>
            {
                var p = new HoldPress();
                int i = 0;
                foreach (object o in L(c["steps"]))
                {
                    var st = O(o);
                    string act = S(st["do"]);
                    object got;
                    switch (act)
                    {
                        case "rules": p = new HoldPress(Rules<PressRules>(st["rules"])); i++; continue;
                        case "start": p.Start(S(st["id"]), D(st["now"])); i++; continue;
                        case "cancel": p.Cancel(); i++; continue;
                        case "tick": got = Snake(p.Tick(D(st["now"]), B(st["keyDown"]), B(st["onPet"]))); break;
                        case "fill": got = p.Fill(D(st["now"])); break;
                        case "active": got = p.Active; break;
                        case "id": got = p.Id; break;
                        default: throw new Exception("unknown step " + act);
                    }
                    Compare(st["expect"], got, $"step {i++} ({act})");
                }
            };
            Ops["send.validate"] = c =>
            {
                SendCheck r = Send.Validate(V(c["from"]), B(c["hit"]), V(c["hitPoint"]), D(c["normalY"]), B(c["sampled"]), V(c["navPoint"]), out Vec3 t);
                Compare(c["expect"], new Dictionary<string, object> { ["result"] = Snake(r), ["target"] = J(t) });
            };
            Ops["send.pick"] = c =>
            {
                var list = new List<SendCandidate>();
                foreach (object o in L(c["pets"]))
                {
                    var p = O(o);
                    list.Add(new SendCandidate { Id = S(p["id"]), Mode = M(p["mode"]), Distance = D(p["distance"]) });
                }
                Compare(c["expect"], Objs(Send.Pick(list, B(c["all"]))));
            };
            Ops["send.spread"] = c => Compare(c["expect"], J(Send.Spread(V(c["spot"]), I(c["index"]), I(c["count"]))));
            Ops["send.lookedAt"] = c =>
            {
                var pts = new List<Vec3>();
                foreach (object o in L(c["points"])) pts.Add(V(o));
                Compare(c["expect"], (double)Send.LookedAt(V(c["eye"]), V(c["forward"]), pts));
            };

            Ops["access.authorize"] = c =>
            {
                var cmd = (PetCommand)Enum.Parse(typeof(PetCommand), S(c["command"]), true);
                Compare(c["expect"], Snake(Access.Authorize(cmd, PetFrom(c["pet"]), S(c["player"]), Rules<AccessRules>(G(c, "rules")))));
            };
            Ops["access.group"] = c => Compare(c["expect"], Snake(Access.GroupOf((PetCommand)Enum.Parse(typeof(PetCommand), S(c["command"]), true))));
            Ops["access.grant"] = c =>
            {
                PetRecord p = PetFrom(c["pet"]);
                bool ch = Access.Grant(p, S(c["player"]));
                Compare(c["expect"], new Dictionary<string, object> { ["changed"] = ch, ["pet"] = PetJsonOf(p) });
            };
            Ops["access.revoke"] = c =>
            {
                PetRecord p = PetFrom(c["pet"]);
                bool ch = Access.Revoke(p, S(c["player"]));
                Compare(c["expect"], new Dictionary<string, object> { ["changed"] = ch, ["pet"] = PetJsonOf(p) });
            };
            Ops["access.transfer"] = c =>
            {
                PetRecord p = PetFrom(c["pet"]);
                TransferResult r = Access.Transfer(p, S(c["from"]), S(c["to"]), I(c["recipientCount"]), I(c["recipientLimit"]));
                Compare(c["expect"], new Dictionary<string, object> { ["result"] = Snake(r), ["pet"] = PetJsonOf(p) });
            };
            Ops["access.ownedBy"] = c =>
            {
                var pets = new List<PetRecord>();
                foreach (object o in L(c["pets"])) pets.Add(PetFrom(o));
                Compare(c["expect"], Objs(Orders.OwnedBy(pets, S(c["owner"]))));
            };

            Ops["name.clean"] = c => Compare(c["expect"], Naming.Clean(S(G(c, "raw")), Rules<NameRules>(G(c, "rules"))));
            Ops["name.validate"] = c =>
            {
                NameResult r = Naming.Validate(S(c["raw"]), Strs(c["taken"]), out string name, Rules<NameRules>(G(c, "rules")));
                Compare(c["expect"], new Dictionary<string, object> { ["result"] = Snake(r), ["name"] = name });
            };
            Ops["name.default"] = c => Compare(c["expect"], Naming.DefaultName(S(c["owner"]), Rules<NameRules>(G(c, "rules"))));
            Ops["name.suggest"] = c => Compare(c["expect"], Objs(Naming.Suggest(Strs(c["pool"]), I(c["count"]), I(c["seed"]), Strs(c["taken"]))));
            Ops["id.safe"] = c => Compare(c["expect"], Ids.Safe(S(G(c, "raw"))));
            Ops["id.field"] = c => Compare(c["expect"], Ids.Field(S(c["raw"])));
            Ops["id.new"] = c => Compare(c["expect"], Ids.NewId(new PetRandom(I(c["seed"])), Strs(c["taken"])));

            Ops["roster.encode"] = c =>
            {
                var pets = new List<PetRecord>();
                foreach (object o in L(c["pets"])) pets.Add(PetFrom(o));
                int max = c.ContainsKey("maxPets") ? I(c["maxPets"]) : Roster.DefaultMaxPets;
                Compare(c["expect"], Roster.Encode(S(c["header"]), S(c["owner"]), pets, max));
            };
            Ops["roster.decode"] = c =>
            {
                int max = c.ContainsKey("maxPets") ? I(c["maxPets"]) : Roster.DefaultMaxPets;
                if (!Roster.TryDecode(S(c["header"]), S(c["line"]), out string owner, out List<PetRecord> pets, max))
                {
                    Compare(c["expect"], new Dictionary<string, object> { ["ok"] = false });
                    return;
                }
                var pl = new List<object>();
                foreach (PetRecord p in pets) pl.Add(PetJsonOf(p));
                Compare(c["expect"], new Dictionary<string, object> { ["ok"] = true, ["owner"] = owner, ["pets"] = pl });
            };
            Ops["roster.f1"] = c => Compare(c["expect"], Roster.F1(D(c["value"])));
            Ops["roster.round"] = c => Compare(c["expect"], (double)Roster.RoundHalfEven(D(c["value"])));

            Ops["save.read"] = c =>
            {
                string text = c.ContainsKey("text") ? S(c["text"]) : PetJson.Write(c["doc"]);
                var o = G(c, "options") as Dictionary<string, object>;
                var opts = new LoadOptions
                {
                    MaxPets = o != null && o.ContainsKey("maxPets") ? I(o["maxPets"]) : 64,
                    ModeFallback = o != null && o.ContainsKey("modeFallback") ? M(o["modeFallback"]) : PetMode.Follow,
                };
                PetState s;
                try
                {
                    s = SaveFormat.Read(text, opts);
                }
                catch (SaveFormatException e)
                {
                    Compare(c["expect"], new Dictionary<string, object> { ["error"] = e.Code });
                    return;
                }
                if (O(c["expect"]).ContainsKey("error")) throw new Exception("expected error " + O(c["expect"])["error"] + ", loaded fine");
                string written = SaveFormat.Write(s);
                Compare(c["expect"], new Dictionary<string, object> { ["state"] = PetJson.Parse(written) });
                Compare(PetJson.Parse(written), PetJson.Parse(SaveFormat.Write(SaveFormat.Read(written, opts))), "round-trip");
            };
        }

        private static FollowInput Input(Dictionary<string, object> d) => new FollowInput
        {
            Mode = M(d["mode"]),
            Pet = V(d["pet"]),
            Owner = V(d["owner"]),
            OwnerForward = V(d["ownerForward"]),
            OwnerSpeed = D(d["ownerSpeed"]),
            OwnerInVehicle = B(d["ownerInVehicle"]),
            HasHome = B(d["hasHome"]),
            Home = V(d["home"]),
            HasStay = B(d["hasStay"]),
            Stay = V(d["stay"]),
            FollowDistance = D(d["followDistance"]),
            HomeWhenAway = B(d["homeWhenAway"]),
            PathBroken = B(d["pathBroken"]),
            Night = B(d["night"]),
        };

        private static void CheckDecision(Dictionary<string, object> exp, FollowDecision d, FollowController ctl, string where)
        {
            var e = new Dictionary<string, object>(exp);
            object within = G(e, "targetWithin");
            e.Remove("targetWithin");
            var got = new Dictionary<string, object>
            {
                ["act"] = Snake(d.Act), ["pose"] = Snake(d.Pose), ["target"] = J(d.Target), ["speed"] = d.Speed,
                ["reason"] = d.Reason, ["awayAtHome"] = ctl.AwayAtHome,
            };
            Compare(e, got, where);
            if (within != null)
            {
                var w = O(within);
                double r = Vec3.FlatDistance(d.Target, V(w["centre"]));
                if (r < D(w["min"]) - Tol || r > D(w["max"]) + Tol) throw new Exception($"{where}: target {r:0.###} m from centre");
            }
        }
    }
}
