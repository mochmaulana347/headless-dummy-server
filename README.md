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
| `pbmobile/gui.py` | GUI Tkinter: ringkasan akun & EXP, login manual, kelola akun utama/dummy, buat & daftar akun dummy, monitor bot beranimasi |
| `pbmobile/protocol.py` | Protokol pbmobile.ch: lobby, login/daftar, room, latihan, battle, frame biner `st`, paket `hit` |
| `pbmobile/ws.py` | WebSocket `wss://` minimal (RFC 6455) tanpa library luar |
| `pbmobile/accounts.py` | Penyimpanan akun (`accounts.json`, sudah di-gitignore) + generator ID/email/password dummy |
| `pbmobile/captcha.py` | Ambil token Cloudflare Turnstile pakai Playwright (opsional) |
| `pbmobile/bot.py` | Bot headless Python: login → latihan akun baru → masuk room → nembak |
| `bot.js` | Bot headless Node 22 (tanpa npm install), versi JS dari `pbmobile/bot.py` |
| `tests/test_protocol.py` | Self-test tanpa jaringan |
| `tests/live_check.py`, `tests/live_account.py` | Cek live ke pbmobile.ch (butuh internet) |
| `tests/capture_ws.py` | Penangkap frame WebSocket browser asli (Playwright) |

## Protokol pbmobile.ch (terverifikasi live)

Semua di bawah ini dicek langsung ke server: login pakai akun dummy asli, room,
latihan, `hit` (server membalas `hp`), sampai frame WebSocket browser asli
ditangkap lewat Playwright.

### 1. Lobby — `wss://pbmobile.ch/ws`

- Server kirim `{"t":"pg","s":<detik>}` tiap 2 detik; balas `{"t":"po","s":<sama>}`.
- Login:
  ```json
  {"t":"hello","login":"ID","pw":"PASS","nick":"ID","plat":"pc","cross":false,
   "dev":"<uuid>","fp":"<hex>.<len>","sts":1,"bin":1,"bv":"34b79e0741","register":false}
  ```
  → `{"t":"welcome","bin":1,"sid":"...","tok":"...","edge":"wss://brl.pbmobile.ch/ws","acct":{...}}`
  atau `{"t":"authfail","text":"...","ts":1?}`.
- Daftar akun: paket sama dengan `register:true` + `email` + `ts` (token
  Cloudflare Turnstile). Tanpa token valid server jawab
  `{"t":"authfail","text":"Confirme o captcha...","ts":1}`. Email tidak
  diverifikasi.
- `acct` berisi `login,name,needNick,needEmail,gold,cash,owned,equip,stats,items,...`.
  `equip` berisi nama senjata: `{"1":"k2","2":"k5","3":"m7","4":"k400",
  "5":"508001","red":"redbulls","blue":"acidpol"}`. Item id-nya ada di tabel
  `WEAPONS` (`k2`→103004 dmg 27, `m4a1`→103060 dmg 26, `ak47`→103119 dmg 33,
  `k5`→202003 dmg 17, `m7`→301001 dmg 60, `k400`→407001 dmg 90).
- Akun baru: `acct.needNick=true`. Pilih nick:
  `{"t":"nickcheck","nick":"X","req":1}` → `{"t":"nickcheck","req":1,"nick":"X","err":null}`,
  lalu `{"t":"setnick","nick":"X","req":2}` → `{"t":"acct","acct":{...,"needNick":false}}`.
  Balasan call dicocokkan lewat `req`, bukan lewat `t`.
- Akun baru kena gerbang latihan: `{"t":"tr_st","k":[],"req":3}` → `{"tr":1}`
  (1 = wajib latihan 3 menit, 2 = verifikasi, 0/3 = bebas). Mulai latihan:
  ```json
  {"t":"tr_go","n":"<nonce 12 hex>","k":[]}
  {"t":"jserr","where":"tr","msg":"sem integrity aimbot <nonce>"}
  ```
  Server lalu otomatis membuat room `"Treino"` (`ai:true, enemies:4, time:3
  menit`) dan mengirim `{"t":"room",...}` + `{"t":"start","room":<id>}`.
  Setelah latihan selesai sampai waktunya habis, `tr_st` jadi `0` dan semua room
  terbuka.
- Room: `{"t":"rooms"}` → `{"t":"rooms","list":[...]}`,
  `{"t":"create","room":{title,pw,mode,kills,time,map,random,lock,obs,joinBlock,balance,ai,sp}}`,
  `{"t":"join","id":<id>}`, `{"t":"set","ready":true}`, `{"t":"start"}` (host),
  `{"t":"leave"}`. Server kirim `{"t":"room","room":{...}}` saat room berubah.

### 2. Match — `start`, `ingame`, `game`, `loaded`

- Setelah `start`, client pindah ke halaman game:
  - kalau server kirim alamat battle (`battle.u`/`battle.k` atau pesan
    `{"t":"battle","battle":{"u":"wss://.../bN","k":"..."}}`), konek ke
    `battle.u + "?k=" + k`, lalu hello/resume dengan `"bk":"<k>"`;
  - kalau tidak (room latihan), konek ke `edge` dari `welcome`
    (mis. `wss://brl.pbmobile.ch/ws`) dengan `"bv":"0bb650b163"`.
- Paket resume game: `{"t":"resume","sid":"...","tok":"...","nick":"...","bk":"...(opsional)","plat":"pc","cross":false,"dev":"...","fp":"...","sts":1,"bin":1,"bv":"0bb650b163"}`.
- Setelah `welcome`: kirim `{"t":"ingame"}` → server balas:
  ```json
  {"t":"game","game":{"map":"Luxville","kills":60,"time":3,"start":...,"ends":...,
   "waiting":0,"waitOf":0,"score":[0,0],"host":"<sid host>",
   "ents":[{"id":"<sid>","name":"...","plat":"pc","team":0,"chara":"redbulls",
            "weapon":"k2","kit":["k5","m7","k400","508001"],"bot":false,"hp":100,...},
           {"id":"b10","name":"Tiger","team":1,"chara":"acidpol","weapon":"ak47",
            "bot":true,"owner":"<sid host>","hp":100,...}]},
   "you":"<sid>","now":<detik server>}
  ```
  Di room AI/latihan, bot punya `"bot":true,"owner":"<sid host>"` dan
  **disimulasikan host**: client host yang mengirim state `st` untuk bot-botnya.
- Kirim `{"t":"loaded"}` setelah siap, lalu selama match:
  - `st` biner ~20 Hz untuk diri sendiri + bot milik host;
  - `{"t":"jserr","where":"q8","msg":"<16 hex>"}` tiap ±1 detik (checksum client web);
  - `{"t":"inp","tc":..,"kb":..,"ms":..}` tiap ±60 detik.
- `st` client→server: `[1][float64 ts epoch-ms][uint8 jumlah][entitas...]`.
  `st` server→client: `[1][len][id pengirim][float64 ts][uint8 jumlah][entitas...]`.
  Tiap entitas: `[len id][id][float32 x,y,z,yaw,pitch]`
  `[flag: 1=crouch, 2=ground, 4=run][int8 mvx*100][int8 mvz*100]`
  `[1 + uint32 item senjata | 0 + len + teks]`.
- **Nembak**: `{"t":"hit","target":"<id>","from":"<sid>","dmg":27,"head":false,"helm":0,"w":103004,"pt":0}`
  → server menerapkan damage dan membalas `{"t":"hp","id":"<target>","hp":73.0,"from":"<sid>","helm":false}`
  (terbukti di tes live: bot 100 → 73 untuk 1 hit K-2, lalu `{"t":"kill",...,"score":[n,0]}`
  saat hp habis; bot respawn dengan `{"t":"spawn","id":"b10",...}`).
- Room AI (`ai:1, enemies:N`) bisa dimainkan host sendirian: `{"t":"start"}`
  langsung menjalankan match vs bot. Room biasa (`ai:0`) butuh minimal 2 pemain.
- Match berakhir di waktu `game.ends` (jam server bisa beda dari jam lokal —
  hitung sisa waktu dari `now` di pesan `game`). Server lalu mengirim
  `{"t":"end","score":[...],"ents":[...]}` + `acct` terbaru dan `room` kembali
  ke `Esperando`. Setelah selesai: `leavegame`.
- **Hadiah/EXP**: server hanya memberi EXP kalau match dianggap "berhadiah".
  Kalau lawan tidak ikut bertanding (diam saja / tanpa damage), server menolak
  dengan `{"t":"error","text":"Partida sem prêmio: sem adversário de verdade."}`
  (untuk lawannya: `"sem participação na partida"`) dan EXP tetap 0. Client web
  juga mengirim `{"t":"result","mode":...,"win":...,"kills":...,"deaths":...,
  "heads":...,"assists":...,"missions":...,"bots":...,"secs":...}` ke lobby
  setelah match; server membalas `result` (exp/point) + `acct` baru. Bot GB
  melakukan keduanya: dummy ikut bergerak + menembak akun utama beberapa kali,
  lalu hasil match dilaporkan. Di Kill Confirmed bot juga menangani event
  `ktag`/`kgone`/`ktake` (kado/dog tag): akun digerakkan ke posisi kado lalu
  mengirim `ktake` (kado pertama untuk dummy, sisanya untuk akun utama).
  Tes live (room kustom kconf 3 menit) membuktikan EXP dan gold akun utama
  bertambah +44 EXP / +22 gold per match (dan akun dummy juga dapat EXP);
  EXP baru masuk setelah server mengirim `end` + `acct` (diverifikasi:
  EXP 132 → 176). Karena itu bot GB selalu menunggu match selesai di server
  (`game.ends - game.now` + jeda), bukan berhenti di durasi yang diset bot —
  kalau bot keluar lebih dulu, `result` dikirim sebelum match berakhir dan
  EXP tidak bertambah. Preset GB di GUI 360 detik (room 5 menit).
  di room kustom tersebut server belum mengirim event `ktag`/`ktake`
  (kill event berisi `kn/vd/score` 0), jadi EXP masuk lewat partisipasi
  dummy + laporan `result`. Kalau server mengirim `ktag` (mis. di room lain),
  bot otomatis bergerak ke posisi kado dan mengambilnya.
- Tes live membuktikan alur penuh akun dummy baru: daftar → `needNick` →
  `setnick` → `tr_st` 1 → `tr_go` → match latihan 3 menit → `tr_st` 0 (semua
  room terbuka) → `create` room AI → `start` → `game` → `hit`/`hp`/`kill`.

### 3. Versi, UA, anti-cheat

- Server menolak UA kosong/tua (`"Navegador desatualizado: atualize o Chrome"`)
  dan `bv` yang salah (`"Seu jogo está desatualizado"`). Client ini mengirim UA
  Chrome modern + `Origin: https://pbmobile.ch` + `Accept-Language`, dan `bv`
  dari `net.js` (`34b79e0741`) / `bundle.js` (`0bb650b163`). Kalau situs update,
  ambil ulang:
  `curl -s https://pbmobile.ch/static/game/net.js | grep -o 'bv:"[0-9a-f]*"'`
  lalu ganti `BUILD_LOBBY`/`BUILD_BATTLE` di `pbmobile/protocol.py` dan `bot.js`.
- Teks `authfail`: `"ID ou senha incorretos."`, `"Confirme o captcha"`,
  `"Acesso bloqueado: hack detectado neste aparelho."` (device/fingerprint
  kena flag), dan pesan versi di atas.
- Server membatasi koneksi beruntun cepat dari satu IP (bisa membalas
  "desatualizado" walau `bv` benar) — tunggu sebentar lalu coba lagi.
- Anti-cheat client web: `jserr` (`q8` checksum, `ovl` overlay asing, `pv`,
  `perf`), `q9`, `inp`. Client headless tidak punya DOM/overlay jadi aman dari
  deteksi overlay — tetap patuhi aturan di bawah.

## Cara pakai GUI Python

Butuh Python 3.8+ (Tkinter sudah termasuk di installer resmi Windows/macOS).

```bash
cd headless-dummy-server
python -m pbmobile.gui
```

Alurnya (menu di kiri, panel log di bawah):

1. **Ringkasan** — kartu status: akun utama (nama, pangkat, bar EXP, gold,
   cash, senjata), jumlah akun dummy terdaftar/total, dan sesi bot (waktu
   berjalan, hit, kill, EXP sesi). Kartu bisa diklik untuk pindah halaman,
   plus daftar aktivitas terakhir dan tombol preset cepat.
2. **Akun** — login manual (ID + password, pilih peran **Utama** atau
   **Dummy**, atau isi dari akun utama) dan daftar semua akun. Klik akun untuk
   melihat detail di panel kanan: pangkat (nama rank pbmobile.ch), bar EXP
   dengan persen (`exp / next`), gold, cash, senjata + damage, K/D, headshot,
   jumlah match/menang, email, status terdaftar, login terakhir, perangkat.
   Data ini tersimpan di `accounts.json` (`profile`) setiap kali login atau
   bot selesai. Tombol: jadikan utama/dummy, salin ID, jalankan bot, hapus,
   muat ulang. Peran utama hanya satu; akun utama lama otomatis jadi dummy.
   *Atur nick* untuk akun baru yang belum punya nick.
3. **Akun Dummy** — buat akun dummy (ID `dmy` + email acak + password, tanpa
   verifikasi), 1–100 sekaligus. Ringkasan total/terdaftar/belum plus progress.
   - *Daftar otomatis*: Playwright mengambil token captcha Turnstile; butuh
     sekali pasang `pip install playwright` lalu `playwright install chromium`.
   - *Daftar manual*: kredensial disalin ke clipboard dan pbmobile.ch dibuka;
     daftar di browser, lalu tekan *Cek login & simpan*.
   - *Cek login & simpan*: memastikan akun valid di server lalu menandai terdaftar.
4. **Jalankan Bot** — konfigurasi di kiri, monitor live di kanan:
   - **Akun**: pilih dari daftar, ketik manual, atau `Semua akun dummy (batch)`
     untuk menjalankan semua dummy terdaftar satu per satu.
   - **Mode bot** (pilihan kartu):
     - *GB (cari EXP)* — room khusus akun kamu sendiri: akun utama bikin room
       terkunci (sandi acak 4 karakter), akun dummy masuk sesuai peran:
       **dummy musuh** (tim lawan, ditembak akun utama, minimal 1) dan
       **dummy teman** (satu tim dengan utama, pengisi syarat minimal pemain
       seperti 4v4: 1 utama + 3 teman vs 4 musuh). Dummy diam lalu respawn
       otomatis, tanpa pemain random. Semua akun kirim PRONTO (ready) sebelum
       host start. Default preset: Kill Confirmed 50 kill, map Construction,
       5 menit, 1 musuh + 0 teman (1v1). Dummy ikut bergerak dan menembak akun
       utama beberapa kali supaya match dihitung server sebagai berhadiah (EXP
       dan gold bertambah; tanpa itu server bilang "Partida sem prêmio").
     - *Room AI* — bikin room sendiri lalu lawan N bot.
     - *Room publik* — otomatis masuk room yang sedang menunggu.
     - *Room tertentu* — masuk ke ID room yang diisi.
     - *Latihan akun* — partida 3 menit vs bot untuk membuka gerbang akun baru
       (setelah selesai `tr_st` jadi 0).
   - **Parameter**: jumlah bot, lama (detik), damage (kosong = otomatis dari
     senjata), jeda hit, jarak maks, kills, menit match, map, mode room,
     dummy musuh, dummy teman, sisipkan headshot, nick.
   - Tombol **Jalankan Bot** / **Stop** + preset (`GB 1v1`, `GB 4v4`, `AI 60s`,
     `Publik`, `Latihan`).
   - **Monitor**: progress bar + waktu berjalan/sisa, tile Hit / Kill / EXP
     sesi (pertambahan + total) / peserta dengan angka beranimasi, grafik laju
     hit, daftar **Proses akun** (Login → Cek latihan → Room → Siap & mulai →
     Match → Selesai) dengan tahap aktif berdenyut, dan daftar peserta (Utama /
     Musuh / Teman) yang menyorot akun yang sedang jalan.
   - **Log**: panel bawah berwarna per jenis pesan (protokol, hit/kill, error,
     OK), timestamp, kilat saat hit/kill, indikator LIVE berdenyut, filter
     Protokol, auto-scroll, Salin, Bersihkan, dan Perbesar/Perkecil.

Catatan penting untuk akun dummy baru: setelah daftar, server minta
1) pilih nick (`setnick`), dan 2) selesaikan **partida latihan 3 menit** vs bot
sebelum semua room terbuka. Bot headless (`pbmobile/bot.py` / `bot.js`) sudah
melakukan keduanya otomatis.

## Cara nembak (intruksi paket)

Pakai `pbmobile/bot.py`, `bot.js`, atau tulis client sendiri. Urutannya:

1. **Login ke lobby** `wss://pbmobile.ch/ws` (lihat paket `hello` di atas).
   Tunggu `welcome`: simpan `sid`, `tok`, dan `edge`. Balas `pg` dengan `po`.
2. **Akun baru**: `nickcheck` + `setnick`, lalu `tr_st`; kalau `tr` = 1/2 kirim
   `tr_go` (+ `jserr where:tr`) dan mainkan match latihan 3 menit (langkah 3-6;
   kirim `st` untuk diri sendiri + bot milik host) sampai `ends` lewat.
3. **Masuk room**: `{"t":"rooms"}` → pilih room (utamakan `state:"Esperando"`,
   `pw:false`, `players < 15`), `{"t":"join","id":<id>}`; atau `{"t":"create","room":{...}}`.
   Host mengirim `{"t":"start"}` kalau pemain cukup.
4. **Tunggu `start`**, lalu konek ke `edge` (atau `battle.u` kalau ada) dengan
   `resume` + `sid`/`tok`/`bv` bundle. Kirim `{"t":"ingame"}` → terima `game`.
   Kirim `{"t":"loaded"}`.
5. **Kirim posisi** `st` biner ~20 Hz (format di atas). Sertakan bot milik host
   (`game.ents` yang `bot:true, owner:<sid kita>`) di frame yang sama.
6. **Nembak** — pakai id target dari `game.ents`/`st`:
   ```json
   {"t":"hit","target":"b11","from":"<sid>","dmg":27,"head":false,"helm":0,"w":103004,"pt":0}
   ```
   `w` = item id senjata (dari `equip["1"]`, tabel `WEAPONS`), `dmg` = damage
   senjata itu. Server membalas `hp` dan membagikan `kill`/`hp` ke pemain lain.
7. **Kalau mati**: `{"t":"spawnme"}`. Tanam bom: `{"t":"arm","id":"<sid>","on":true}`
   (lepas: `on:false`), defuse pakai `{"t":"disarm",...}`. Keluar: `{"t":"leavegame"}`.

Aturan supaya tidak dianggap curang / kena ban:

- Hormati jeda tembak senjata (`--delay`; K-2/M4A1 sekitar 0.07–0.09 detik) dan
  jangan kirim `dmg` melebihi damage senjata (headshot ±2.5x).
- Kirim `st` rutin ~20 Hz walaupun diam; jangan teleport/terbang.
- Balas `pg` → `po`; kirim `jserr q8` tiap ±1 detik; kirim `inp` tiap ±60 detik.
- Pakai satu device/fingerprint per akun dummy (GUI menyimpan `dev` + `fp` per
  akun) supaya tidak terlihat seperti banyak akun dari satu perangkat.

## Tanpa VPS — 3 cara jalanin bot

Tidak wajib VPS. Pilih yang paling gampang buat kamu:

1. **PC / laptop (paling simpel kalau ada)** — install Python 3.8+ (atau Node 22
   untuk `bot.js`), lalu:
   ```bash
   python -m pbmobile.bot --user dmy123456 --pass rahasia --create --ai 4 --seconds 60
   # atau GUI login/daftar akun:
   python -m pbmobile.gui
   ```
   Jalan selama PC nyala. Tidak perlu install apa pun lagi (stdlib saja).
2. **HP Android (Termux, tanpa VPS)** —
   `pkg install python` di Termux, taruh repo ini di HP, lalu jalankan perintah
   `python -m pbmobile.bot ...` yang sama. Bisa jalan di background selama HP
   nyala. GUI Tkinter butuh X11/VNC, jadi cukup pakai bot CLI-nya.
3. **GitHub Actions (tanpa device nyala sama sekali, cocok dari iPhone)** —
   di repo ini sudah ada workflow **bot**: buka tab **Actions** → pilih **bot**
   → **Run workflow** → isi ID, password (pakai akun dummy karena password
   muncul di log run), mode `create` + jumlah bot, lama detik → Run. Bot jalan
   di server GitHub gratis (repo public); akun baru otomatis menjalankan
   latihan 3 menit dulu. Batas nyaman ±5 menit per run (timeout 15 menit).
   Mau jalan otomatis terjadwal? Tambah `schedule: cron` di workflow.

VPS baru diperlukan kalau mau bot jalan 24 jam nonstop, banyak akun sekaligus,
atau tanpa bergantung ke PC/HP yang nyala. Untuk 1–beberapa akun dummy, tiga
cara di atas sudah cukup.

## Bot headless

Python (butuh akun di `accounts.json` dari GUI, atau `--user/--pass`):

```bash
python -m pbmobile.bot --user dmy123456 --pass rahasia --room auto --seconds 30
python -m pbmobile.bot --user dmy123456 --pass rahasia --create --ai 4 --seconds 60
```

Opsi penting: `--dmg 26` (default: damage senjata akun), `--delay 0.08`,
`--range 80`, `--head`, `--create`, `--ai <jumlah bot>` (room latihan AI, host
bisa mulai sendiri), `--room <id>`, `--map Downtown`, `--mode dm|bomb`,
`--kills 20`, `--time-min 10`, `--nick <nama>` (akun baru),
`--training-seconds 200`, `--skip-training`.

Mode **GB** (akun utama nembak akun dummy di 1 room terkunci, tanpa orang
random; dummy diambil dari akun dummy terdaftar di `accounts.json`):

```bash
python -m pbmobile.bot --gb --user akun_utama --pass rahasia --seconds 300 \
    --map Downtown --kills 100 --time-min 15
# 4v4: 1 utama + 3 dummy teman (se tim) vs 4 dummy musuh (butuh 7 dummy)
python -m pbmobile.bot --gb --user akun_utama --pass rahasia \
    --gb-enemies 4 --gb-teammates 3 --mode kconf --map Construction \
    --kills 50 --time-min 5
# atau tentukan dummy manual: --gb-dummies "dummy1:pass1,dummy2:pass2" --gb-max 2
```

`--gb-enemies` = jumlah dummy musuh (tim lawan, ditembak utama, minimal 1),
`--gb-teammates` = jumlah dummy teman (satu tim dengan akun utama, untuk
memenuhi syarat minimal pemain seperti 4v4).

Daftar akun baru dari CLI: `--register --email x@mailinator.com --ts <token>`.

Node 22+ (tanpa npm install):

```bash
node bot.js dmy123456 rahasia --room auto --seconds 30 --nick NamaNick
node bot.js dmy123456 rahasia --create --ai 4 --seconds 60 --dmg 26 --delay 0.08
```

Opsi Node sama seperti Python (pakai tanda minus, mis. `--training-seconds 200`,
`--skip-training`, `--state-interval 0.05`, `--wait-start 180`, `--nick Nama`).

## Catatan

- `accounts.json` berisi password akun — jangan di-commit (sudah di `.gitignore`).
- Akun dummy butuh 1x latihan 3 menit sebelum bisa masuk room biasa (gerbang
  server untuk akun baru) — bot sudah otomatis menjalankannya.
- Project ini tidak resmi; PBMobile adalah proyek penggemar PB. Pakai akun dummy
  untuk eksperimen, dan ingat server punya anti-cheat sendiri (risiko ban ada di
  tangan pemain).
