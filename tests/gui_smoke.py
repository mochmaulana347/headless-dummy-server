"""Smoke test GUI Tkinter tanpa display (jalankan dengan xvfb-run).

Memastikan layout bisa dibuat, preset & mode bot (termasuk GB) bekerja,
detail akun + EXP tampil, animasi indikator berjalan, dan log bisa diisi.
"""
import os
import sys
import tempfile

os.environ["PB_ACCOUNTS"] = os.path.join(tempfile.gettempdir(), "pb_accounts_smoke.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.gui import App  # noqa: E402


def main():
    try:
        os.remove(os.environ["PB_ACCOUNTS"])
    except Exception:
        pass
    app = App()
    app.update()
    # navigasi halaman
    for key in ("overview", "bot", "accounts", "dummy", "overview"):
        app._show_page(key)
        app.update()
    assert app._page == "overview"

    # preset & mode: room AI
    app.preset_ai()
    app.update()
    assert app._mode_options["ai"].selected is True
    app.ent_bot_user.insert(0, "dmy123")
    app.ent_bot_pass.insert(0, "rahasia")
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "bot", spec
    job = spec["jobs"][0]
    assert job["create"] is True and job["ai"] == 4, job
    assert job["user"] == "dmy123" and job["password"] == "rahasia", job
    # mode training
    app.preset_training()
    app.update()
    spec = app._bot_jobs()
    job = spec["jobs"][0]
    assert job["training_only"] is True, job
    assert job["training_seconds"] >= 200, job
    # mode publik
    app.preset_public()
    app.update()
    spec = app._bot_jobs()
    job = spec["jobs"][0]
    assert job["create"] is False and job["room"] == "auto", job

    # mode GB: akun utama + dummy terdaftar (default: kconf 50 kill, Construction, 5 mnt)
    profile = {
        "name": "Korban", "rank": 4, "exp": 1200, "base": 1000, "next": 2000,
        "gold": 10, "cash": 2, "kills": 10, "deaths": 3, "heads": 4,
        "matches": 5, "wins": 2, "assists": 1, "weapon": "k2",
    }
    app.store.upsert("dmykorban", "pwkorban", role="dummy", registered=True,
                     profile=profile)
    app.refresh_accounts()
    # detail akun menampilkan pangkat + EXP
    app._update_detail(app.store.find("dmykorban"))
    app.update()
    assert "Sargento" in app.detail_rank.cget("text"), app.detail_rank.cget("text")
    assert "1.200 / 2.000" in app.detail_exp.cget("text"), app.detail_exp.cget("text")
    assert "20%" in app.detail_exp.cget("text"), app.detail_exp.cget("text")
    assert app.detail_fields["gold"].cget("text") == "10"
    assert app.detail_fields["kd"].cget("text").startswith("10 / 3")
    # ringkasan utama kosong
    assert "Belum ada" in app.ov_main_name.cget("text")

    app.preset_gb()
    app.update()
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "gb", spec
    assert spec["main"]["gb"] is True, spec["main"]
    assert spec["main"]["user"] == "dmy123", spec["main"]
    assert [d["user"] for d in spec["dummies"]] == ["dmykorban"], spec["dummies"]
    assert [d["side"] for d in spec["dummies"]] == ["enemy"], spec["dummies"]
    assert spec["main"]["gb_enemies"] == 1 and spec["main"]["gb_teammates"] == 0, spec["main"]
    assert spec["main"]["mode"] == "kconf", spec["main"]
    assert spec["main"]["map"] == "Construction", spec["main"]
    assert spec["main"]["kills"] == 50 and spec["main"]["time_min"] == 5, spec["main"]
    # peserta tampil sesuai peran
    app._build_participants(spec)
    app.update()
    assert "dmy123" in app._participants and "dmykorban" in app._participants
    app._set_active_participant("dmy123")
    assert app._active_participant == "dmy123"

    # GB 4v4: 1 utama + 3 teman vs 4 musuh (butuh 4 musuh + 3 teman)
    for extra in ("dmyteman", "dmy3", "dmy4", "dmy5", "dmy6", "dmy7"):
        app.store.upsert(extra, "pw" + extra, role="dummy", registered=True)
    app.refresh_accounts()
    app.preset_gb44()
    app.update()
    assert app.var_gb_enemies.get() == "4" and app.var_gb_teammates.get() == "3"
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "gb", spec
    sides = [d["side"] for d in spec["dummies"]]
    assert sides == ["enemy"] * 4 + ["team"] * 3, sides
    assert spec["main"]["gb_enemies"] == 4 and spec["main"]["gb_teammates"] == 3, spec["main"]

    # ganti mode room -> default kills/menit/map ikut menyesuaikan
    app.var_room_mode.set("bomb — Bomb")
    app._on_room_mode_change()
    app.update()
    assert app.var_kills.get() == "5" and app.var_minutes.get() == "3", (
        app.var_kills.get(), app.var_minutes.get())
    assert app.var_map.get() == "Downtown", app.var_map.get()

    # statistik live + animasi
    app._apply_stats({"phase": "match", "account": "dmy123", "shots": 5, "kills": 1,
                      "bots": 1, "remaining": 40.0, "total": 60.0, "message": "GB jalan",
                      "exp": 1500, "exp_gain": 50, "rank": 4})
    app.update()
    assert app.prog["value"] > 0, app.prog["value"]
    assert app.steps.active == 4, app.steps
    assert app.steps.states[0] == "done" and app.steps.states[4] == "active"
    for _ in range(40):
        app.prog.step_anim()
        app.ov_main_bar.step_anim()
    for _ in range(40):
        app._animate()
    app.update()
    assert app.lbl_hits.cget("text") == "5", app.lbl_hits.cget("text")
    assert app.lbl_kills.cget("text") == "1", app.lbl_kills.cget("text")
    assert app.lbl_exp.cget("text") == "+50", app.lbl_exp.cget("text")
    assert "1.500" in app.sub_exp.cget("text"), app.sub_exp.cget("text")
    assert "00:40" in app.lbl_remain.cget("text"), app.lbl_remain.cget("text")
    assert "00:20" in app.lbl_elapsed.cget("text"), app.lbl_elapsed.cget("text")
    app.spark.add(2.5)
    app.spark.add(4.0)
    app.update()

    # log + warna + aktivitas + filter + ukuran
    app._append_log("->", '{"t":"hello"}')
    app._append_log("<-", '{"t":"welcome"}')
    app._append_log("KILL", "kill dmykorban (total 3)")
    app._append_log("HIT", "hit dmykorban dmg 27")
    app._append_log("OK", "login sukses")
    app._append_log("ERR", "contoh error")
    app.update()
    assert "kill dmykorban" in app.logbox.get("1.0", "end")
    assert "kill dmykorban" in app.activity_box.get("1.0", "end")
    app.var_show_proto.set(True)
    app._apply_log_filter()
    app.var_autoscroll.set(False)
    app.var_autoscroll.set(True)
    app.toggle_log_size()
    assert int(app.logbox.cget("height")) == 22
    app.toggle_log_size()
    assert int(app.logbox.cget("height")) == 8
    app.clear_log()
    assert app.logbox.get("1.0", "end").strip() == ""
    app._tick()
    app.destroy()
    print("GUI SMOKE OK")


if __name__ == "__main__":
    main()
