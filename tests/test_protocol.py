"""Self-test tanpa jaringan: encode/decode st, akun, payload hello.

Catatan format (dari net.js / bundle.js pbmobile.ch):
  - client -> server : [1][float64 ts][uint8 jumlah][entitas...]
  - server -> client : [1][uint8 len][id pengirim][float64 ts][uint8 jumlah][entitas...]
  - batch (v2)       : [2][uint16 jumlah]{[uint16 panjang][record server]...}
"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile import accounts, protocol  # noqa: E402


def server_frame(from_id, ts, ents):
    """Bentuk frame 'st' seperti yang dikirim server ke client (ada id pengirim)."""
    client = protocol.encode_st(ts, ents)
    fid = str(from_id).encode()
    return bytes([1, len(fid)]) + fid + client[1:]


class TestStCodec(unittest.TestCase):
    def test_encode_client_format(self):
        raw = protocol.encode_st(123, [{"id": "a", "p": [1, 2, 3], "w": 7}])
        # [versi=1][float64 ts][jumlah=1][len id][id]...
        self.assertEqual(raw[0], 1)
        self.assertEqual(struct.unpack_from("<d", raw, 1)[0], 123)
        self.assertEqual(raw[9], 1)
        self.assertEqual(raw[10], 1)
        self.assertEqual(raw[11:12], b"a")

    def test_decode_server_frame(self):
        ents = [
            {"id": "abc123", "p": [1.25, 2.5, -3.75], "y": 0.5, "pi": -0.25,
             "c": 1, "g": 1, "r": 0, "mv": [0.5, -0.25], "w": 103004},
            {"id": "42", "p": [0, 0, 0], "y": 0, "pi": 0,
             "c": 0, "g": 0, "r": 1, "mv": [0, 0], "w": 103119},
        ]
        frame = server_frame("playerA", 1700000000000, ents)
        recs = protocol.decode_st(frame)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["from"], "playerA")
        self.assertEqual(rec["ts"], 1700000000000)
        self.assertEqual(len(rec["ents"]), 2)
        a, b = rec["ents"]
        self.assertEqual(a["id"], "abc123")
        self.assertEqual(a["w"], 103004)
        self.assertEqual(a["c"], 1)
        self.assertEqual(a["g"], 1)
        self.assertAlmostEqual(a["mv"][0], 0.5, places=2)
        self.assertAlmostEqual(a["p"][2], -3.75, places=2)
        self.assertEqual(b["id"], "42")
        self.assertEqual(b["r"], 1)
        self.assertEqual(b["g"], 0)

    def test_decode_string_weapon(self):
        frame = server_frame("x", 5, [{"id": "x", "p": [1, 2, 3], "w": "k2"}])
        rec = protocol.decode_st(frame)[0]
        self.assertEqual(rec["ents"][0]["w"], "k2")

    def test_batch_v2(self):
        rec1 = server_frame("a", 10, [{"id": "a", "p": [1, 1, 1], "w": 1}])
        rec2 = server_frame("b", 20, [{"id": "b", "p": [2, 2, 2], "w": 2}])
        batch = (bytes([2]) + struct.pack("<H", 2)
                 + struct.pack("<H", len(rec1)) + rec1
                 + struct.pack("<H", len(rec2)) + rec2)
        recs = protocol.decode_st(batch)
        self.assertEqual([r["ts"] for r in recs], [10, 20])
        self.assertEqual([r["from"] for r in recs], ["a", "b"])
        self.assertEqual(recs[1]["ents"][0]["id"], "b")

    def test_garbage_does_not_raise(self):
        self.assertEqual(protocol.decode_st(b"\x01\x02"), [])
        self.assertEqual(protocol.decode_st(b""), [])


class TestAccounts(unittest.TestCase):
    def test_dummy_roles_and_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "accounts.json")
            store = accounts.AccountStore(path)
            a = store.generate_dummy()
            self.assertRegex(a["id"], r"^dmy[0-9a-z]{6}$")
            self.assertLessEqual(len(a["id"]), 16)
            self.assertIn("@", a["email"])
            self.assertFalse(a["registered"])
            b = store.generate_dummy()
            store.set_role(a["id"], accounts.ROLE_UTAMA)
            store.set_role(b["id"], accounts.ROLE_UTAMA)
            self.assertEqual(store.utama()["id"], b["id"])
            self.assertEqual(store.find(a["id"])["role"], accounts.ROLE_DUMMY)
            store.upsert(a["id"], registered=True, last_login="2026-01-01 00:00:00")
            store2 = accounts.AccountStore(path)
            self.assertTrue(store2.find(a["id"])["registered"])
            self.assertEqual(len(store2.accounts), 2)

    def test_profile_and_exp_merge(self):
        from pbmobile import bot as botmod
        acct = {
            "login": "dmyx", "name": "Korban", "gold": 120, "cash": 5,
            "equip": {"1": "k2", "red": "redbulls"},
            "stats": {"rank": 4, "exp": 1200, "base": 1000, "next": 2000,
                      "kills": 10, "deaths": 2, "heads": 3, "matches": 4, "wins": 2},
        }
        prof = accounts.profile_from_acct(acct, "dmyx")
        self.assertEqual(prof["name"], "Korban")
        self.assertEqual(prof["rank"], 4)
        self.assertEqual(prof["exp"], 1200)
        self.assertEqual(prof["weapon"], "k2")
        self.assertEqual(prof["kills"], 10)
        with tempfile.TemporaryDirectory() as tmp:
            store = accounts.AccountStore(os.path.join(tmp, "accounts.json"))
            store.upsert("dmyx", "pw", role=accounts.ROLE_UTAMA)
            saved = store.save_profile("dmyx", acct)
            self.assertEqual(saved["exp"], 1200)
            self.assertEqual(store.find("dmyx")["profile"]["rank"], 4)
        st = {}
        self.assertFalse(botmod._merge_acct_stats(st, acct, "dmyx"))
        self.assertEqual(st["exp"], 1200)
        self.assertEqual(st["exp_gain"], 0)
        acct2 = dict(acct, stats=dict(acct["stats"], exp=1350))
        self.assertTrue(botmod._merge_acct_stats(st, acct2, "dmyx"))
        self.assertEqual(st["exp"], 1350)
        self.assertEqual(st["exp_gain"], 150)
        self.assertEqual(botmod._merge_acct_stats(st, None, "dmyx"), False)

    def test_extract_and_report_result(self):
        from pbmobile import bot as botmod
        end_msg = {
            "t": "end", "score": [20, 5],
            "ents": [
                {"id": "me1", "team": 0, "kills": 12, "deaths": 2, "heads": 3,
                 "assists": 1, "missions": 0},
                {"id": "x2", "team": 1, "kills": 5, "deaths": 12},
            ],
        }
        f = botmod._extract_result(end_msg, "me1", 0, {"kills": 1})
        self.assertEqual(f["kills"], 12)
        self.assertEqual(f["deaths"], 2)
        self.assertEqual(f["heads"], 3)
        self.assertEqual(f["win"], 1)
        f2 = botmod._extract_result({"score": [5, 20]}, "me1", 0, {"kills": 4})
        self.assertEqual(f2["kills"], 4)
        self.assertEqual(f2["win"], 0)
        f3 = botmod._extract_result({"score": [7, 7]}, "me1", 0, {})
        self.assertEqual(f3["win"], -1)

        class FakeClient:
            def __init__(self):
                self.calls = []

            def report_result(self, **kw):
                self.calls.append(kw)
                acct = {"login": "dmyx", "name": "Korban", "gold": 30, "cash": 1,
                        "stats": {"rank": 4, "exp": 1400, "base": 1000, "next": 2000}}
                return {"result": {"exp": 50, "point": 5}, "acct": acct}

        st = {"exp": 1200, "exp_start": 1200, "exp_gain": 0}
        logs = []
        fc = FakeClient()
        m = botmod._report_result(fc, "kconf", f, bots=0, secs=35,
                                  emit=lambda tag, text: logs.append((tag, text)),
                                  stats=st, login="dmyx")
        self.assertTrue(m)
        call = fc.calls[0]
        self.assertEqual(call["mode"], "kconf")
        self.assertEqual(call["kills"], 12)
        self.assertEqual(call["win"], 1)
        self.assertEqual(call["secs"], 35)
        self.assertIs(call["treino"], False)
        self.assertEqual(st["exp"], 1400)
        self.assertEqual(st["exp_gain"], 200)
        self.assertTrue(any(tag == "OK" and "+50 EXP" in text for tag, text in logs))


class TestProtocolHelpers(unittest.TestCase):
    def test_weapon_item_from_acct(self):
        self.assertEqual(protocol.weapon_item({"equip": {"1": 103004}}), 103004)
        self.assertEqual(protocol.weapon_item({"equip": {"1": "k2"}}), 103004)
        self.assertEqual(protocol.weapon_item({"equip": {"1": "k400"}}), 407001)
        self.assertEqual(protocol.weapon_item({"equip": {"1": "103119"}}), 103119)
        self.assertEqual(protocol.weapon_item({}), 0)
        self.assertEqual(protocol.weapon_item(None), 0)
        self.assertEqual(protocol.weapon_damage({"equip": {"1": "k2"}}), 27.0)
        self.assertEqual(protocol.weapon_damage({}), 26.0)

    def test_hello_shape(self):
        c = protocol.PMClient(device="dev-1", fp="abcd.80", silent=True)
        sent = []
        c.ws = type("FakeWS", (), {"send_text": lambda self, t: sent.append(t)})()
        c._hello("hello", nick="u1", login="u1", pw="pw", register=False)
        import json
        msg = json.loads(sent[0])
        self.assertEqual(msg["t"], "hello")
        self.assertEqual(msg["login"], "u1")
        self.assertIs(msg["register"], False)
        self.assertEqual(msg["dev"], "dev-1")
        self.assertEqual(msg["bv"], protocol.BUILD_LOBBY)
        self.assertEqual(msg["bin"], 1)

    def test_owned_bot_ents(self):
        game_msg = {"t": "game", "game": {"ents": [
            {"id": "me1", "bot": False},
            {"id": "b10", "bot": True, "owner": "me1", "weapon": "ak47"},
            {"id": "b11", "bot": True, "owner": "lain", "weapon": "m4a1"},
            {"id": "b12", "bot": True, "owner": "me1", "weapon": "k2"},
        ]}}
        bots = protocol.owned_bot_ents(game_msg, "me1")
        self.assertEqual([b["id"] for b in bots], ["b10", "b12"])
        self.assertEqual(bots[0]["w"], 103119)
        self.assertEqual(bots[1]["w"], 103004)
        self.assertEqual(protocol.owned_bot_ents(None, "me1"), [])

    def test_fp_format(self):
        fp = protocol.make_fp()
        self.assertRegex(fp, r"^[0-9a-f]{8}\.\d+$")

    def test_make_args_defaults(self):
        from pbmobile import bot as botmod
        args = botmod.make_args(user="u1", password="p1", create=True, ai=4)
        self.assertEqual(args.user, "u1")
        self.assertTrue(args.create)
        self.assertEqual(args.ai, 4)
        self.assertEqual(args.mode, "dm")
        self.assertFalse(args.head)
        self.assertEqual(args.platform, "pc")
        self.assertIsNone(args.dmg)
        self.assertFalse(args.gb)
        self.assertEqual(args.gb_max, 0)

    def test_gb_dummy_list(self):
        from pbmobile import accounts, bot as botmod
        with tempfile.TemporaryDirectory() as tmp:
            store = accounts.AccountStore(os.path.join(tmp, "accounts.json"))
            d1 = store.generate_dummy()
            d2 = store.generate_dummy()
            store.upsert(d1["id"], registered=True)
            store.upsert(d2["id"], registered=True)
            store.upsert("utama1", "pw", role=accounts.ROLE_UTAMA, registered=True)
            store.upsert("belumdaftar", "pw", role=accounts.ROLE_DUMMY, registered=False)
            args = botmod.make_args(user="utama1", gb=True)
            lst = botmod._gb_dummy_list(args, store, "utama1", lambda *a: None)
            # default: 1 musuh saja (1v1)
            self.assertEqual([x["user"] for x in lst], [d1["id"]])
            self.assertEqual([x["side"] for x in lst], ["enemy"])
            args.gb_max = 1
            self.assertEqual(len(botmod._gb_dummy_list(args, store, "utama1", lambda *a: None)), 1)
            args.gb_max = 0
            args.gb_enemies = 2
            lst = botmod._gb_dummy_list(args, store, "utama1", lambda *a: None)
            self.assertEqual([x["user"] for x in lst], [d1["id"], d2["id"]])
            self.assertEqual([x["side"] for x in lst], ["enemy", "enemy"])
            args.gb_enemies = 1
            args.gb_teammates = 1
            lst = botmod._gb_dummy_list(args, store, "utama1", lambda *a: None)
            self.assertEqual([x["side"] for x in lst], ["enemy", "team"])
            args.gb_teammates = 0
            args.gb_dummies = "dmyx:pwx"
            lst2 = botmod._gb_dummy_list(args, store, "utama1", lambda *a: None)
            self.assertEqual(lst2, [{"user": "dmyx", "password": "pwx", "device": None,
                                     "fp": None, "side": "enemy"}])

    def test_battle_client_url_modes(self):
        b1 = protocol.BattleClient("wss://sgd.pbmobile.app/b1", "KUNCI", "sid1", "tok1", "nick",
                                   silent=True)
        self.assertEqual(b1.url, "wss://sgd.pbmobile.app/b1?k=KUNCI")
        self.assertEqual(b1.build, protocol.BUILD_BATTLE)
        b2 = protocol.BattleClient(protocol.LOBBY_URL, None, "sid1", "tok1", "nick", silent=True)
        self.assertEqual(b2.url, protocol.LOBBY_URL)
        self.assertEqual(b2.build, protocol.BUILD_BATTLE)
        b3 = protocol.BattleClient(None, None, "sid1", "tok1", "nick", silent=True,
                                   edge="wss://brl.pbmobile.ch/ws")
        self.assertEqual(b3.url, "wss://brl.pbmobile.ch/ws")
        self.assertEqual(b3.build, protocol.BUILD_BATTLE)


if __name__ == "__main__":
    unittest.main()
