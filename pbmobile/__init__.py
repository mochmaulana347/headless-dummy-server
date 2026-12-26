"""Client headless untuk server PBMobile (pbmobile.ch).

Isi paket ini murni Python standard library (tanpa dependensi luar):
  - ws.py       : WebSocket wss:// minimal (RFC 6455)
  - protocol.py : protokol lobby + battle pbmobile.ch (login/daftar, room, st biner, hit)
  - accounts.py : penyimpanan akun (utama / dummy) + generator email dummy
  - captcha.py  : ambil token Cloudflare Turnstile pakai Playwright (opsional)
  - gui.py      : GUI Tkinter untuk login manual & buat akun dummy
  - bot.py      : bot headless: login, masuk room, lalu "nembak" (kirim paket hit)
"""

__all__ = ["ws", "protocol", "accounts"]
