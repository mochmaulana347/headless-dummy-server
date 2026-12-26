"""GUI Python (Tkinter) untuk login akun PBMobile + buat akun dummy.

Jalankan dari folder repo:
    python -m pbmobile.gui

Alur:
  - Tab "Login": login manual ke pbmobile.ch, pilih peran akun (utama / dummy).
  - Tab "Akun Dummy": generate ID + email + password, lalu daftar otomatis
    (butuh Playwright untuk captcha Turnstile) atau daftar manual lewat browser.
  - Tab "Daftar Akun": kelola akun tersimpan (login, jadi utama/dummy, hapus).
"""
import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, simpledialog, ttk

from .accounts import AccountStore, ROLE_DUMMY, ROLE_UTAMA
from .protocol import (
    AuthError, PMClient, make_device, make_fp, weapon_damage, weapon_item,
)

SITE = "https://pbmobile.ch/"


def short_acct(acct):
    if not acct:
        return "(data akun kosong)"
    stats = acct.get("stats") or {}
    equip = acct.get("equip") or {}
    wname = equip.get("1") or "-"
    witem = weapon_item(acct)
    parts = [
        "nama: %s" % (acct.get("name") or acct.get("login") or "-"),
        "gold: %s" % acct.get("gold", 0),
        "cash: %s" % acct.get("cash", 0),
        "rank: %s" % stats.get("rank", 0),
        "exp: %s" % stats.get("exp", 0),
        "senjata: %s (%s, dmg %s)" % (wname, witem, weapon_damage(acct)),
    ]
    if acct.get("needNick"):
        parts.append("nick belum dipilih")
    return " | ".join(parts)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PBMobile Headless — Login Akun")
        self.geometry("880x680")
        self.minsize(760, 560)
        self.store = AccountStore()
        self.q = queue.Queue()
        self.busy = False
        self.accounts_view = None
        self._build_ui()
        self.refresh_accounts()
        self.after(120, self._pump)
        self.set_status("Siap. Akun disimpan di: %s" % self.store.path)

    # ---------------- UI ----------------
    def _build_ui(self):
        head = ttk.Frame(self, padding=(10, 8))
        head.pack(fill="x")
        ttk.Label(head, text="PBMobile Headless", font=("TkDefaultFont", 14, "bold")).pack(side="left")
        self.status = ttk.Label(head, text="", anchor="e")
        self.status.pack(side="right")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self.tab_login = ttk.Frame(nb, padding=12)
        self.tab_dummy = ttk.Frame(nb, padding=12)
        self.tab_list = ttk.Frame(nb, padding=12)
        nb.add(self.tab_login, text="Login")
        nb.add(self.tab_dummy, text="Akun Dummy (auto email)")
        nb.add(self.tab_list, text="Daftar Akun")
        self._build_login_tab()
        self._build_dummy_tab()
        self._build_list_tab()

        logf = ttk.LabelFrame(self, text="Log protokol (pbmobile.ch)", padding=6)
        logf.pack(fill="both", expand=False, padx=10, pady=(0, 10))
        self.logbox = tk.Text(logf, height=10, state="disabled", wrap="word")
        self.logbox.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(logf, command=self.logbox.yview)
        sb.pack(side="right", fill="y")
        self.logbox.configure(yscrollcommand=sb.set)

    def _build_login_tab(self):
        f = self.tab_login
        ttk.Label(f, text="Login manual ke server pbmobile.ch", font=("TkDefaultFont", 11, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Label(f, text="ID akun").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_login_id = ttk.Entry(f, width=32)
        self.ent_login_id.grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(f, text="Password").grid(row=2, column=0, sticky="w", pady=4)
        self.ent_login_pw = ttk.Entry(f, width=32, show="*")
        self.ent_login_pw.grid(row=2, column=1, sticky="w", pady=4)

        ttk.Label(f, text="Peran akun").grid(row=3, column=0, sticky="w", pady=4)
        rolef = ttk.Frame(f)
        rolef.grid(row=3, column=1, sticky="w", pady=4)
        self.var_role = tk.StringVar(value=ROLE_UTAMA)
        ttk.Radiobutton(rolef, text="Akun utama", value=ROLE_UTAMA, variable=self.var_role).pack(side="left")
        ttk.Radiobutton(rolef, text="Dummy", value=ROLE_DUMMY, variable=self.var_role).pack(side="left", padx=(12, 0))

        self.var_save = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Simpan ke daftar akun", variable=self.var_save).grid(
            row=4, column=1, sticky="w", pady=4)

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 6))
        self.btn_login = ttk.Button(btns, text="Login ke pbmobile.ch", command=self.on_login)
        self.btn_login.pack(side="left")
        ttk.Button(btns, text="Atur nick", command=self.on_set_nick).pack(side="left", padx=8)
        ttk.Button(btns, text="Buka pbmobile.ch", command=lambda: webbrowser.open(SITE)).pack(side="left", padx=8)
        ttk.Button(btns, text="Isi dari akun utama", command=self.fill_utama).pack(side="left")

        self.lbl_login_result = ttk.Label(f, text="Belum login.", wraplength=760, justify="left")
        self.lbl_login_result.grid(row=6, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Label(f, text=(
            "Catatan: login cukup ID + password. Server bisa menolak kalau ID/password salah\n"
            "atau akun kena ban. Peran 'utama' hanya satu — akun utama lama otomatis jadi dummy."
        ), foreground="#666").grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))

    def _build_dummy_tab(self):
        f = self.tab_dummy
        ttk.Label(f, text="Buat akun dummy (email tidak perlu verifikasi)",
                  font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        ttk.Label(f, text=(
            "Server pbmobile.ch mewajibkan captcha Cloudflare Turnstile saat pendaftaran.\n"
            "Mode otomatis memakai Playwright (opsional):  pip install playwright  lalu  playwright install chromium\n"
            "Kalau belum ada Playwright, pakai mode manual: kredensial disalin, daftar lewat browser, lalu cek login."
        ), foreground="#555", justify="left").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 10))

        ttk.Label(f, text="Jumlah akun dummy").grid(row=2, column=0, sticky="w", pady=4)
        self.var_count = tk.StringVar(value="1")
        ttk.Spinbox(f, from_=1, to=100, width=6, textvariable=self.var_count).grid(row=2, column=1, sticky="w", pady=4)

        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=4, sticky="w", pady=10)
        self.btn_gen = ttk.Button(btns, text="Generate kredensial dummy", command=self.on_generate)
        self.btn_gen.pack(side="left")
        self.btn_auto = ttk.Button(btns, text="Daftar otomatis (Playwright)", command=self.on_auto_register)
        self.btn_auto.pack(side="left", padx=8)
        self.btn_manual = ttk.Button(btns, text="Daftar manual lewat browser", command=self.on_manual_register)
        self.btn_manual.pack(side="left", padx=8)
        self.btn_check = ttk.Button(btns, text="Cek login & simpan", command=self.on_check_selected)
        self.btn_check.pack(side="left", padx=8)

        self.lbl_dummy = ttk.Label(f, text="", wraplength=780, justify="left", foreground="#0a5")
        self.lbl_dummy.grid(row=4, column=0, columnspan=4, sticky="w", pady=8)

        self.txt_dummy = tk.Text(f, height=12, width=100)
        self.txt_dummy.grid(row=5, column=0, columnspan=4, sticky="nsew", pady=6)
        f.rowconfigure(5, weight=1)
        f.columnconfigure(3, weight=1)

    def _build_list_tab(self):
        f = self.tab_list
        cols = ("id", "role", "email", "status", "last")
        self.accounts_view = ttk.Treeview(f, columns=cols, show="headings", height=14)
        for c, title, w in (
            ("id", "ID", 140), ("role", "Peran", 80), ("email", "Email", 240),
            ("status", "Terdaftar", 90), ("last", "Terakhir login", 150),
        ):
            self.accounts_view.heading(c, text=title)
            self.accounts_view.column(c, width=w, anchor="w")
        self.accounts_view.pack(fill="both", expand=True)
        self.accounts_view.bind("<Double-1>", lambda e: self.on_login_selected())

        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Login akun terpilih", command=self.on_login_selected).pack(side="left")
        ttk.Button(btns, text="Jadikan akun utama", command=lambda: self.on_set_role(ROLE_UTAMA)).pack(side="left", padx=8)
        ttk.Button(btns, text="Jadikan dummy", command=lambda: self.on_set_role(ROLE_DUMMY)).pack(side="left")
        ttk.Button(btns, text="Salin ID & password", command=self.on_copy_selected).pack(side="left", padx=8)
        ttk.Button(btns, text="Hapus akun", command=self.on_delete_selected).pack(side="left")
        ttk.Button(btns, text="Muat ulang", command=self.refresh_accounts).pack(side="right")

    # ---------------- thread & queue ----------------
    def log(self, tag, text):
        self.q.put(("log", "[%s] %s" % (tag, text)))

    def set_status(self, text):
        self.q.put(("status", text))

    def _pump(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "log":
                    self._append_log(item[1])
                elif kind == "status":
                    self.status.configure(text=item[1])
                elif kind == "refresh":
                    self.refresh_accounts()
                elif kind == "login_ok":
                    self._login_done(item[1])
                elif kind == "info":
                    messagebox.showinfo(item[1], item[2])
                elif kind == "error":
                    messagebox.showerror(item[1], item[2])
                elif kind == "busy":
                    self._set_busy(item[1])
                elif kind == "dummy_text":
                    self._set_dummy_text(item[1])
                elif kind == "label":
                    self.lbl_dummy.configure(text=item[1])
        except queue.Empty:
            pass
        self.after(120, self._pump)

    def _append_log(self, line):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", line + "\n")
        if int(self.logbox.index("end-1c").split(".")[0]) > 500:
            self.logbox.delete("1.0", "100.0")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for w in (self.btn_login, self.btn_gen, self.btn_auto, self.btn_manual, self.btn_check):
            try:
                w.configure(state=state)
            except Exception:
                pass

    def run_bg(self, fn, on_error_title="Error"):
        if self.busy:
            return
        self.q.put(("busy", True))

        def runner():
            try:
                fn()
            except AuthError as exc:
                self.error(on_error_title, exc.text)
            except Exception as exc:
                self.error(on_error_title, str(exc))
            finally:
                self.q.put(("busy", False))
                self.q.put(("refresh",))

        threading.Thread(target=runner, daemon=True).start()

    def error(self, title, msg):
        self.q.put(("error", title, msg))

    # ---------------- akun ----------------
    def refresh_accounts(self):
        if not self.accounts_view:
            return
        for i in self.accounts_view.get_children():
            self.accounts_view.delete(i)
        for acc in self.store.accounts:
            self.accounts_view.insert("", "end", values=(
                acc.get("id"), "UTAMA" if acc.get("role") == ROLE_UTAMA else "dummy",
                acc.get("email", ""), "ya" if acc.get("registered") else "belum",
                acc.get("last_login", ""),
            ))
        utama = self.store.utama()
        self.set_status("Akun utama: %s | total akun: %d | %s" % (
            utama.get("id") if utama else "(belum ada)", len(self.store.accounts), self.store.path))

    def selected_account(self):
        sel = self.accounts_view.selection() if self.accounts_view else ()
        if not sel:
            return None
        vals = self.accounts_view.item(sel[0], "values")
        return self.store.find(vals[0]) if vals else None

    def fill_utama(self):
        acc = self.store.utama()
        if not acc:
            messagebox.showinfo("Akun utama", "Belum ada akun utama di daftar.")
            return
        self.ent_login_id.delete(0, "end")
        self.ent_login_id.insert(0, acc["id"])
        self.ent_login_pw.delete(0, "end")
        self.ent_login_pw.insert(0, acc.get("password", ""))
        self.var_role.set(ROLE_UTAMA)

    # ---------------- login ----------------
    def on_login(self):
        login = self.ent_login_id.get().strip()
        pw = self.ent_login_pw.get()
        if not login or not pw:
            messagebox.showwarning("Login", "Isi ID dan password dulu.")
            return
        role = self.var_role.get()
        save = self.var_save.get()
        existing = self.store.find(login)

        def job():
            device = (existing.get("device") if existing else "") or make_device()
            fp = (existing.get("fp") if existing else "") or make_fp()
            self.log("GUI", "login %s sebagai %s..." % (login, role))
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            if save:
                self.store.upsert(
                    login, pw, role=role, registered=True, device=device, fp=fp,
                    email=(existing.get("email") if existing else "") or "",
                    last_login=time.strftime("%Y-%m-%d %H:%M:%S"),
                )
                self.store.set_role(login, role)
            self.q.put(("login_ok", acct))

        self.run_bg(job, "Login gagal")

    def _login_done(self, acct):
        self.lbl_login_result.configure(text="Login OK — " + short_acct(acct))
        self.log("GUI", "login sukses: " + short_acct(acct))

    def on_set_nick(self):
        """Akun baru dari server punya needNick=true; pilih nick lewat sini."""
        login = self.ent_login_id.get().strip()
        pw = self.ent_login_pw.get()
        if not login or not pw:
            messagebox.showwarning("Atur nick", "Isi ID dan password dulu.")
            return
        nick = simpledialog.askstring("Atur nick", "Nick baru (2-16 huruf/angka/spasi):", parent=self)
        if not nick:
            return
        nick = nick.strip()
        existing = self.store.find(login)

        def job():
            device = (existing.get("device") if existing else "") or make_device()
            fp = (existing.get("fp") if existing else "") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
                chk = client.check_nick(nick)
                if chk and chk.get("err"):
                    raise RuntimeError(chk["err"])
                client.set_nick(nick)
                acct = client.acct
            finally:
                client.close()
            self.q.put(("login_ok", acct))
            self.q.put(("label", "Nick %s tersimpan untuk %s." % (nick, login)))

        self.run_bg(job, "Atur nick gagal")

    def on_login_selected(self):
        acc = self.selected_account()
        if not acc:
            messagebox.showinfo("Login", "Pilih akun di daftar dulu.")
            return
        login, pw = acc["id"], acc.get("password", "")

        def job():
            device = acc.get("device") or make_device()
            fp = acc.get("fp") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            self.store.upsert(login, pw, device=device, fp=fp, registered=True,
                              last_login=time.strftime("%Y-%m-%d %H:%M:%S"))
            self.q.put(("login_ok", acct))

        self.run_bg(job, "Login gagal")

    # ---------------- dummy ----------------
    def _count(self):
        try:
            return max(1, min(100, int(self.var_count.get())))
        except Exception:
            return 1

    def on_generate(self):
        n = self._count()
        rows = []
        for _ in range(n):
            acc = self.store.generate_dummy()
            rows.append("%s | %s | %s" % (acc["id"], acc["password"], acc["email"]))
        self._set_dummy_text("\n".join(rows))
        self.q.put(("label", "%d akun dummy dibuat (belum didaftarkan)." % n))
        self.log("GUI", "%d kredensial dummy dibuat" % n)

    def _set_dummy_text(self, text):
        self.txt_dummy.delete("1.0", "end")
        self.txt_dummy.insert("1.0", text)

    def _unregistered(self):
        return [a for a in self.store.dummies() if not a.get("registered")]

    def on_auto_register(self):
        pending = self._unregistered()
        if not pending:
            messagebox.showinfo("Akun dummy", "Tidak ada akun dummy yang belum terdaftar.\n"
                                              "Klik 'Generate kredensial dummy' dulu.")
            return
        try:
            from . import captcha
            if not captcha.have_playwright():
                raise RuntimeError("BELUM")
        except Exception:
            messagebox.showinfo(
                "Playwright belum ada",
                "Daftar otomatis butuh Playwright untuk captcha Turnstile:\n\n"
                "    pip install playwright\n    playwright install chromium\n\n"
                "Atau pakai tombol 'Daftar manual lewat browser'.")
            return

        def job():
            from . import captcha
            ok = 0
            gagal = 0
            with captcha.TurnstileSession() as sess:
                for i, acc in enumerate(pending, 1):
                    self.q.put(("label", "Mendaftarkan %d/%d: %s..." % (i, len(pending), acc["id"])))
                    device = acc.get("device") or make_device()
                    fp = acc.get("fp") or make_fp()
                    try:
                        token = sess.token(timeout=60)
                        self._register_once(acc, token, device, fp)
                        ok += 1
                        self.log("GUI", "dummy %s terdaftar" % acc["id"])
                    except AuthError as exc:
                        if exc.need_captcha:
                            try:
                                token = sess.token(timeout=60)
                                self._register_once(acc, token, device, fp)
                                ok += 1
                                continue
                            except Exception as exc2:
                                exc = exc2
                        gagal += 1
                        self.log("GUI", "dummy %s gagal: %s" % (acc["id"], exc))
                        self.store.upsert(acc["id"], note="gagal daftar: %s" % exc)
                    except Exception as exc:
                        gagal += 1
                        self.log("GUI", "dummy %s gagal: %s" % (acc["id"], exc))
                        self.store.upsert(acc["id"], note="gagal daftar: %s" % exc)
            self.q.put(("label", "Selesai: %d berhasil, %d gagal." % (ok, gagal)))
            self.q.put(("info", "Akun dummy", "Selesai: %d berhasil, %d gagal." % (ok, gagal)))

        self.run_bg(job, "Gagal daftar otomatis")

    def _register_once(self, acc, token, device, fp):
        client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
        client.connect_lobby()
        try:
            client.register(acc["id"], acc["password"], acc["email"], ts=token)
        finally:
            acct = client.acct
            client.close()
        self.store.upsert(
            acc["id"], acc["password"], email=acc["email"], role=ROLE_DUMMY,
            device=device, fp=fp, registered=True, note="",
            last_login=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        self.log("GUI", "daftar OK %s -> %s" % (acc["id"], short_acct(acct)))
        return acct

    def on_manual_register(self):
        pending = self._unregistered()
        if not pending:
            pending = [self.store.generate_dummy()]
        acc = pending[0]
        text = "ID: %s\nEmail: %s\nPassword: %s" % (acc["id"], acc["email"], acc["password"])
        self._set_dummy_text(text)
        try:
            self.clipboard_clear()
            self.clipboard_append("%s\n%s\n%s" % (acc["id"], acc["email"], acc["password"]))
        except Exception:
            pass
        self.q.put(("label", "Kredensial disalin ke clipboard. Daftar di browser (DAFTAR), pakai email bebas — "
                             "tidak perlu verifikasi. Setelah itu klik 'Cek login & simpan'."))
        webbrowser.open(SITE)

    def on_check_selected(self):
        acc = self.selected_account() or (self._unregistered() or [None])[0]
        if not acc:
            messagebox.showinfo("Cek login", "Pilih akun di tab 'Daftar Akun' dulu.")
            return
        login, pw = acc["id"], acc.get("password", "")

        def job():
            device = acc.get("device") or make_device()
            fp = acc.get("fp") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            self.store.upsert(login, pw, role=acc.get("role") or ROLE_DUMMY, device=device, fp=fp,
                              registered=True, note="", last_login=time.strftime("%Y-%m-%d %H:%M:%S"))
            self.q.put(("login_ok", acct))
            self.q.put(("label", "Akun %s valid & tersimpan." % login))

        self.run_bg(job, "Cek login gagal")

    # ---------------- daftar akun ----------------
    def on_set_role(self, role):
        acc = self.selected_account()
        if not acc:
            return
        self.store.set_role(acc["id"], role)
        self.refresh_accounts()

    def on_copy_selected(self):
        acc = self.selected_account()
        if not acc:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append("%s\n%s" % (acc["id"], acc.get("password", "")))
            self.set_status("ID & password %s disalin." % acc["id"])
        except Exception:
            pass

    def on_delete_selected(self):
        acc = self.selected_account()
        if not acc:
            return
        if messagebox.askyesno("Hapus akun", "Hapus %s dari daftar? (akun di server tidak terhapus)" % acc["id"]):
            self.store.remove(acc["id"])
            self.refresh_accounts()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
