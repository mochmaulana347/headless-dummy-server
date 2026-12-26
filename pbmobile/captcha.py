"""Ambil token Cloudflare Turnstile untuk pendaftaran akun PBMobile.

Server pbmobile.ch mewajibkan token Turnstile saat {t:'hello', register:true}.
Token hanya bisa didapat dari browser yang menjalankan widget Turnstile dengan
site key publik situs (diambil dari https://pbmobile.ch/cc.js).

Playwright bersifat OPSIONAL:
    pip install playwright
    playwright install chromium

Kalau Playwright tidak terpasang (atau captcha gagal), akun dummy tetap bisa
didaftarkan manual lewat browser: GUI sudah menyiapkan ID, email, dan password.
"""
import re
import time

SITE = "https://pbmobile.ch/"
SITE_KEY_DEFAULT = "0x4AAAAAAFW0hJ-oqPGHAxOY"


def site_key():
    """Baca TS_KEY dari /cc.js (fallback ke nilai yang diketahui)."""
    try:
        import urllib.request
        with urllib.request.urlopen("https://pbmobile.ch/cc.js", timeout=15) as r:
            text = r.read().decode("utf-8", "replace")
        m = re.search(r"TS_KEY='([\w-]+)'", text)
        if m:
            return m.group(1)
    except Exception:
        pass
    return SITE_KEY_DEFAULT


def have_playwright():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


_RENDER_JS = r"""
({sitekey}) => {
  window.__pbTs = { token: '', err: '' };
  const load = () => new Promise((res, rej) => {
    if (window.turnstile) return res();
    const s = document.createElement('script');
    s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
    s.onload = res;
    s.onerror = () => rej(new Error('script turnstile gagal dimuat'));
    document.head.appendChild(s);
  });
  return load().then(() => {
    const old = document.getElementById('pb-ts-box');
    if (old) old.remove();
    try { if (window.__pbTsWid) turnstile.remove(window.__pbTsWid); } catch (e) {}
    const el = document.createElement('div');
    el.id = 'pb-ts-box';
    el.style.cssText = 'position:fixed;left:10px;top:10px;width:320px;height:80px;z-index:2147483647;background:#fff';
    document.body.appendChild(el);
    window.__pbTsWid = turnstile.render(el, {
      sitekey: sitekey,
      theme: 'dark',
      language: 'pt',
      callback: (t) => { window.__pbTs.token = t; },
      'error-callback': (e) => { window.__pbTs.err = 'captcha: ' + String(e); },
      'timeout-callback': () => { window.__pbTs.err = 'captcha: timeout'; },
      'expired-callback': () => {},
    });
    return true;
  });
}
"""


class TurnstileSession:
    """Satu browser headless untuk mengambil banyak token Turnstile."""

    def __init__(self, headless=True):
        self.headless = headless
        self._pw = None
        self._browser = None
        self._ctx = None
        self._page = None
        self.key = site_key()

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            raise RuntimeError("Playwright belum terpasang.\n"
                               "Jalankan: pip install playwright && playwright install chromium")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        self._ctx = self._browser.new_context(
            locale="pt-BR",
            viewport={"width": 1280, "height": 800},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"),
        )
        self._page = self._ctx.new_page()
        self._page.goto(SITE, wait_until="domcontentloaded", timeout=60000)
        return self

    def _try_click_checkbox(self):
        """Turnstile mode managed kadang minta klik 'Verify you are human'."""
        for frame in list(self._page.frames):
            if frame == self._page.main_frame:
                continue
            for sel in ("input[type=checkbox]", "[role=checkbox]", "label"):
                try:
                    loc = frame.locator(sel).first
                    if loc.count() and loc.is_visible():
                        loc.click(timeout=1500)
                        return True
                except Exception:
                    continue
        return False

    def token(self, timeout=60):
        if not self._page:
            raise RuntimeError("TurnstileSession belum dibuka")
        self._page.evaluate(_RENDER_JS, {"sitekey": self.key})
        end = time.time() + timeout
        clicked_at = 0.0
        while time.time() < end:
            self._page.wait_for_timeout(400)
            state = self._page.evaluate(
                "() => ({t: (window.__pbTs && window.__pbTs.token) || '', "
                "e: (window.__pbTs && window.__pbTs.err) || ''})")
            if state.get("t"):
                return state["t"]
            if state.get("e"):
                raise RuntimeError(state["e"])
            # kalau 4 detik belum dapat token, coba klik checkbox di iframe
            if time.time() - clicked_at > 4.0:
                clicked_at = time.time()
                try:
                    self._try_click_checkbox()
                except Exception:
                    pass
        raise RuntimeError("timeout menunggu token Turnstile")

    def __exit__(self, *exc):
        for obj in (self._ctx, self._browser):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        return False


def turnstile_token(timeout=60):
    """Ambil satu token Turnstile (buka-tutup browser)."""
    with TurnstileSession() as s:
        return s.token(timeout=timeout)
