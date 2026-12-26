# Demo Headless Dummy Lokal

Prototype belajar: server game kecil + client bot tanpa interface.
Semua lokal, akun dummy bikinan sendiri, bukan server game siapa pun.

## Cara jalanin

Terminal 1:
```
node server.js
```

Terminal 2:
```
node bot.js
```

Atau satu perintah:
```
node server.js & sleep 1; node bot.js; kill %1
```

## Yang dibuktikan

1. Server hanya menerima paket JSON: hello, login, create_room,
   join_room, ready, plant_bomb, hit, match_end.
2. Client bot tidak menggambar apa pun. Tidak ada browser,
   tidak ada interface, tidak ada karakter.
3. Lawan di room adalah akun dummy yang juga program dan diam saja.
4. Hasil match (EXP/gold/level) naik hanya dari laporan paket.
5. Diulang 3 match otomatis. Inilah pola dasar bot GB:
   handshake -> room -> dummy masuk -> ready -> laporan aksi -> result -> ulang.

## Kenapa ini bisa dijual sebagai jasa (versi aman)

Pola yang sama dipakai untuk automasi headless sistem milik klien sendiri:
bot Telegram, automasi API/scraping, relay game live, load testing,
dan client tanpa interface untuk web/game milik klien.

## Versi WebSocket

Server:
```
ACCESS_CODE=kode-rahasia node ws-server.js
```

Client dari PC lain (Node 22+):
```
node client-pc.js ws://localhost:8790 kode-rahasia
```

Client web: buka `web-ws/index.html` lewat hosting statis apa pun
(misalnya Vercel), isi alamat `wss://...` dan kode aksesnya.
