# PBMobile Headless — client untuk server pbmobile.ch

Repo ini sebelumnya cuma demo server lokal (`server.js`, `bot.js`) dengan protokol
karangan sendiri. Sekarang isinya client headless yang benar-benar bicara ke
server **pbmobile.ch** (game Point Blank di browser), lengkap dengan GUI Python
untuk login akun utama / dummy.

Tanpa dependency untuk fitur inti (Python standard library + Node 22).
Playwright hanya opsional, untuk captcha saat pendaftaran akun dummy.

## Perlu buka browser?

Tidak — kecuali satu hal: **captcha pendaftaran akun baru**.

- Login, daftar room, bikin/masuk room, match, kirim posisi (`st`), nembak
  (`hit`), respawn: semua lewat WebSocket langsung ke server (lihat
  `pbmobile/protocol.py` dan `bot.js`), tanpa game dibuka.
- Server pbmobile.ch mewajibkan token Cloudflare Turnstile di paket
  `{t:'hello', register:true}`. Token itu cuma bisa dibuat oleh browser yang
  memuat widget Turnstile. Jadi browser/Playwright dipakai **sekali per akun
  baru** untuk mengambil token; setelah akun jadi, login cukup ID+password
  lewat WebSocket.
- GUI punya dua jalur daftar: otomatis (Playwright headless, tanpa jendela) atau
  manual (buka pbmobile.ch sekali di browser, isi ID/email/password yang sudah
  disiapkan GUI). Login akun lama tidak pernah membuka browser.

## Isi repo

| File | Fungsi |
| --- | --- |
| `pbmobile/gui.py` | GUI Tkinter: login manual, pilih akun utama/dummy, buat akun dummy (email otomatis) |
| `pbmobile/protocol.py` | Protokol pbmobile.ch: lobby, login/daftar, room, battle, frame biner `st`, paket `hit` |
| `pbmobile/ws.py` | WebSocket `wss://` minimal (RFC 6455) tanpa library luar |
| `pbmobile/accounts.py` | Penyimpanan akun (`accounts.json`, sudah di-gitignore) + generator ID/email/password dummy |
| `pbmobile/captcha.py` | Ambil token Cloudflare Turnstile pakai Playwright (opsional) |
| `pbmobile/bot.py` | Bot headless Python: login → masuk room → nembak |
| `bot.js` | Bot headless Node 22 (tanpa npm install), versi JS dari `pbmobile/bot.py` |
| `tests/test_protocol.py` | Self-test tanpa jaringan |

## Yang sudah dicek dari pbmobile.ch

- **Lobby**: `wss://pbmobile.ch/ws` (JSON). Server kirim `{"t":"pg","s":...}`
  tiap 2 detik, client wajib balas `{"t":"po","s":...}`.
- **Login**: `{"t":"hello","login":"ID","pw":"PASS","nick":"ID","plat":"pc","dev":"<uuid>","fp":"<hash>.<len>","sts":1,"bin":1,"bv":"34b79e0741","register":false}`
  → `{"t":"welcome","sid":"...","tok":"...","acct":{...}}` atau
  `{"t":"authfail","text":"..."}`. Login tidak perlu captcha.
- **Daftar akun**: pesan yang sama dengan `register:true` + `email` + `ts`
  (token Cloudflare Turnstile). Kalau `ts` kosong/asal, server jawab
  `{"t":"authfail","text":"Confirme o captcha...","ts":1}`.
  Email cuma disimpan untuk reset password — **tidak ada verifikasi email**,
  jadi format email valid apa pun bisa dipakai berkali-kali.
- **Room**: `{"t":"rooms"}` → `{"t":"rooms","list":[...]}`,
  `{"t":"create","room":{title,pw,mode,kills,time,map,random,lock,obs,joinBlock,balance,ai,sp}}`,
  `{"t":"join","id":<id>}`, `{"t":"set","ready":true}`, `{"t":"start"}` (host),
  `{"t":"leave"}`. Server membalas `{"t":"room","room":{...}}` tiap ada perubahan.
- **Match**: server mengirim `{"t":"start","room":{...},"battle":{"u":"wss://.../bN","k":"<kunci>"}}`.
  Client connect ke `battle.u + "?k=" + battle.k`, lalu kirim
  `{"t":"hello"|"resume","sid":...,"tok":...,"bk":"<kunci>",...}`, dapat `welcome`,
  lalu kirim `{"t":"loaded"}`.
- **Posisi pemain** (`st`): frame **biner** (format di `protocol.py: encode_st` /
  `decode_st`), dikirim rutin sekitar 20x per detik berisi `[id, posisi xyz, yaw,
  pitch, flag crouch/ground/run, mv, id senjata]`.
- **Nembak** (`hit`): paket JSON client-authoritative:
  `{"t":"hit","target":"<id lawan>","from":"<sid kita>","dmg":26,"head":false,"helm":0,"w":103004,"pt":0}`.
- Pesan lain di match: `loaded`, `ingame`, `spawnme` (respawn setelah mati),
  `arm`/`disarm` (tanam/defuse bom), `kcskip`, `fx`, `chat`, `leavegame`,
  `inp` (`tc`/`kb`/`ms` = hitungan input manusia, dikirim tiap 60 detik).
- **Versi & UA**: server menolak `User-Agent` kosong/terlalu tua
  (`"Navegador desatualizado: atualize o Chrome"`) dan `bv` yang tidak cocok
  (`"Seu jogo está desatualizado"`). Client ini mengirim UA Chrome modern +
  `Origin` + `Accept-Language`, dan `bv` `34b79e0741` (lobby) / `0bb650b163`
  (battle) yang diambil dari `net.js` dan `bundle.js` pbmobile.ch. Kalau situs
  update dan server bilang "jogo desatualizado", ambil ulang:
  `curl https://pbmobile.ch/static/game/net.js | grep -o 'bv:"[0-9a-f]*"'`
  lalu ganti `BUILD_LOBBY` / `BUILD_BATTLE` di `pbmobile/protocol.py` dan `bot.js`.
- **Login tidak perlu captcha**; daftar akun perlu token Turnstile.
- Server membalas `authfail` dengan teks Portugal: `"ID ou senha incorretos."`
  (kredensial salah), `"Confirme o captcha"` (`ts:1`), `"Acesso bloqueado:
  hack detectado neste aparelho."` (device/fingerprint kena flag), atau pesan
  versi di atas. `pbmobile.bot` / GUI menampilkan pesan ini apa adanya.
- Anti-cheat: client web mengirim `jserr` (error JS, overlay asing), `q9`,
  `inp`, dan server klaim memeriksa tiap tiro/gerakan. Client headless tidak
  kena deteksi overlay DOM karena tidak punya DOM — tetap saja, patuhi aturan
  di bagian "Cara nembak" supaya tidak dicurigai.

## Cara pakai GUI Python

Butuh Python 3.8+ (Tkinter sudah termasuk di installer resmi Windows/macOS).

```bash
cd headless-dummy-server
python -m pbmobile.gui
```

Alurnya:

1. **Tab Login** — isi ID + password, pilih peran **Akun utama** atau **Dummy**,
   lalu klik *Login ke pbmobile.ch*. Kalau berhasil, data akun (gold, cash, rank,
   item senjata) muncul dan akun tersimpan di `accounts.json` dengan perannya.
   Kalau peran utama dipilih, akun utama sebelumnya otomatis turun jadi dummy
   (utama cuma satu).
2. **Tab Akun Dummy (auto email)** — klik *Generate kredensial dummy* untuk
   membuat ID `dmy` + email acak + password tanpa verifikasi. Isi jumlah dulu
   kalau mau bikin banyak sekaligus (1–100).
   - *Daftar otomatis (Playwright)*: mendaftarkan semua dummy; captcha Turnstile
     diambil otomatis lewat browser headless. Butuh sekali pasang:
     `pip install playwright` lalu `playwright install chromium`.
   - *Daftar manual lewat browser*: ID/email/password disalin ke clipboard dan
     pbmobile.ch terbuka; klik DAFTAR di browser, isi kredensial itu, lalu tekan
     *Cek login & simpan*. Cara ini selalu bisa walau tanpa Playwright.
   - *Cek login & simpan*: memastikan akun benar-benar valid di server lalu
     menandainya terdaftar.
3. **Tab Daftar Akun** — semua akun tersimpan; bisa login, set/jadikan utama,
   jadikan dummy, salin ID+password, atau hapus. Akun dummy yang belum terdaftar
   ditandai "belum".

## Cara nembak (intruksi paket)

Pakai `pbmobile/bot.py`, `bot.js`, atau tulis client sendiri. Urutannya:

1. **Login ke lobby** `wss://pbmobile.ch/ws`
   ```json
   {"t":"hello","login":"dmy123456","pw":"rahasia","nick":"dmy123456","plat":"pc","cross":false,"dev":"<uuid>","fp":"<hex>.<len>","sts":1,"bin":1,"bv":"34b79e0741","register":false}
   ```
   Tunggu `welcome` (simpan `sid` dan `tok`; `sid` = id entitas kita di match).
   Selalu balas `{"t":"pg","s":N}` dengan `{"t":"po","s":N}`.

2. **Masuk room**
   ```json
   {"t":"rooms"}
   ```
   Pilih room yang `pw`-nya kosong dan belum penuh, lalu:
   ```json
   {"t":"join","id":123}
   ```
   atau bikin sendiri:
   ```json
   {"t":"create","room":{"title":"Dummy Bot Room","pw":"","mode":"dm","kills":20,"time":10,"map":"Downtown","random":false,"lock":{"p":true,"s":true,"m":true,"t":true,"rpg":false},"obs":{"tp":false,"fc":false,"en":false,"hp":false},"joinBlock":false,"balance":1,"ai":0,"sp":""}}
   ```
   Host mengirim `{"t":"start"}` kalau pemain sudah cukup (minimal 2).

3. **Tunggu match** — server mengirim
   ```json
   {"t":"start","room":{...},"battle":{"u":"wss://sgd.pbmobile.app/b1","k":"<kunci>"}}
   ```

4. **Connect ke battle** `battle.u + "?k=" + encodeURIComponent(battle.k)`, kirim:
   ```json
   {"t":"resume","sid":"<sid>","tok":"<tok>","bk":"<kunci>","nick":"dmy123456","plat":"pc","dev":"<uuid>","fp":"<hex>.<len>","sts":1,"bin":1,"bv":"0bb650b163"}
   ```
   Setelah `welcome`, kirim `{"t":"loaded"}`. Server lalu kirim `go`, `round`,
   `st` biner, `spawn`, `kill`, dst.

5. **Kirim posisi** (biner `st`, ~20 Hz, pemain berdiri di posisi lalu):
   ```
   01                                  # versi
   <float64 LE ts epoch ms>            # waktu (naik terus)
   01                                  # jumlah entitas
   <uint8 len><id>                     # sid kita
   <float32 x, y, z, yaw, pitch>       # posisi & arah
   <uint8 flag>                        # 1=crouch, 2=ground, 4=run
   <int8 mv.x*100><int8 mv.z*100>      # gerakan
   <uint8 1><uint32 item senjata>      # atau <uint8 0><uint8 len><teks>
   ```

6. **Nembak** — saat ada entitas lain di `st` (jarak wajar, misal ≤ 80 m),
   kirim:
   ```json
   {"t":"hit","target":"<id lawan>","from":"<sid kita>","dmg":26,"head":false,"helm":0,"w":103004,"pt":0}
   ```
   `w` = item id senjata (dari `acct.equip["1"]`), `dmg` = damage senjata itu.
   Server menerima laporan hit dari client (tidak ada raycast di server), lalu
   membagikan `hp`/`kill` ke pemain lain.

7. **Kalau mati**: kirim `{"t":"spawnme"}` (client web menunggu ±8 detik).
   Tanam bom: `{"t":"arm","id":"<sid>","on":true}` (lepas: `on:false`), defuse
   pakai `{"t":"disarm",...}`.

Aturan supaya tidak dianggap curang / kena ban:

- Hormati jeda tembak senjata (`--delay`; K-2/M4A1 sekitar 0.07–0.09 detik) dan
  jangan kirim `dmg` melebihi damage senjata (headshot ±2.5x).
- Kirim `st` rutin ~20 Hz walaupun diam; jangan teleport/terbang.
- Balas `pg` → `po`; jangan putus-sambung terus-menerus.
- Kirim `{"t":"inp","tc":3,"kb":8,"ms":25}` tiap ±60 detik (laporan input).
- Pakai satu device/fingerprint per akun dummy (GUI menyimpan `dev` + `fp`
  per akun) supaya tidak terlihat seperti banyak akun dari satu perangkat.

## Bot headless

Python (butuh akun di `accounts.json` dari GUI, atau `--user/--pass`):

```bash
python -m pbmobile.bot --user dmy123456 --pass rahasia --room auto --seconds 30
python -m pbmobile.bot --user dmy123456 --pass rahasia --create --seconds 60
```

Opsi penting: `--dmg 26`, `--delay 0.08`, `--range 80`, `--head`, `--create`,
`--room <id>`, `--map Downtown`, `--mode dm|bomb`, `--kills 20`, `--time-min 10`.
Daftar akun baru dari CLI: `--register --email x@mailinator.com --ts <token>`.

Node 22+ (tanpa npm install):

```bash
node bot.js dmy123456 rahasia --room auto --seconds 30
node bot.js dmy123456 rahasia --create --seconds 60 --dmg 26 --delay 0.08
```

## Catatan

- `accounts.json` berisi password akun — jangan di-commit (sudah di `.gitignore`).
- Project ini tidak resmi; PBMobile adalah proyek penggemar PB. Pakai akun dummy
  untuk eksperimen, dan ingat server punya anti-cheat sendiri (risiko ban ada di
  tangan pemain).
