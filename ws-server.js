// Server WebSocket dummy. Jalan di mesin Muse, diakses user dari PC-nya
// lewat tunnel. Server bikinan kita sendiri, akun dummy, bukan game siapa pun.
// Tanpa dependensi: handshake + frame WebSocket ditulis manual (RFC 6455).
const http = require("http");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const PORT = 8790;
const CODE_FILE = path.join(__dirname, "tunnel", "access-code.txt");
const ACCESS_CODE = process.env.ACCESS_CODE || (fs.existsSync(CODE_FILE) ? fs.readFileSync(CODE_FILE, "utf8").trim() : "");

const accounts = new Map();
const rooms = new Map();
let roomSeq = 0;

function log(text) { console.log(`[WS-SERVER] ${text}`); }

// ---- WebSocket framing ----
function encodeFrame(text) {
  const payload = Buffer.from(text);
  const len = payload.length;
  let header;
  if (len < 126) {
    header = Buffer.from([0x81, len]);
  } else if (len < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x81; header[1] = 126; header.writeUInt16BE(len, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x81; header[1] = 127; header.writeBigUInt64BE(BigInt(len), 2);
  }
  return Buffer.concat([header, payload]);
}

function send(socket, msg) {
  if (!socket.destroyed) socket.write(encodeFrame(JSON.stringify(msg)));
}

function decodeFrames(socket, chunk, onText) {
  socket.wsBuffer = Buffer.concat([socket.wsBuffer || Buffer.alloc(0), chunk]);
  while (true) {
    const buf = socket.wsBuffer;
    if (buf.length < 2) return;
    const opcode = buf[0] & 0x0f;
    const masked = (buf[1] & 0x80) !== 0;
    let len = buf[1] & 0x7f;
    let offset = 2;
    if (len === 126) { if (buf.length < 4) return; len = buf.readUInt16BE(2); offset = 4; }
    else if (len === 127) { if (buf.length < 10) return; len = Number(buf.readBigUInt64BE(2)); offset = 10; }
    const maskLen = masked ? 4 : 0;
    if (buf.length < offset + maskLen + len) return;
    let payload = buf.slice(offset + maskLen, offset + maskLen + len);
    if (masked) {
      const mask = buf.slice(offset, offset + 4);
      payload = Buffer.from(payload.map((b, i) => b ^ mask[i % 4]));
    }
    socket.wsBuffer = buf.slice(offset + maskLen + len);
    if (opcode === 0x8) { socket.end(); return; }          // close
    if (opcode === 0x9) {                                   // ping -> pong
      const pong = Buffer.from([0x8a, payload.length]);
      socket.write(Buffer.concat([pong, payload]));
      continue;
    }
    if (opcode === 0x1) onText(payload.toString());         // text
  }
}

// ---- Game dummy ----
function handle(socket, msg) {
  const from = socket.username;
  switch (msg.type) {
    case "hello":
      log(`<- hello dari client versi ${msg.version}`);
      return send(socket, { type: "welcome", server: "dummy-ws-muse", heartbeatSec: 5 });
    case "ping":
      return send(socket, { type: "pong" });
    case "login": {
      socket.username = msg.username;
      if (!accounts.has(msg.username)) accounts.set(msg.username, { exp: 0, gold: 0, level: 1 });
      const acc = accounts.get(msg.username);
      log(`<- login ${msg.username} (EXP ${acc.exp}, gold ${acc.gold})`);
      return send(socket, { type: "login_ok", username: msg.username, ...acc });
    }
    case "create_room": {
      const roomId = "room-" + (++roomSeq);
      rooms.set(roomId, { mode: msg.mode || "bomb", players: [socket], ready: new Set() });
      socket.roomId = roomId;
      log(`<- ${from} bikin ${roomId} mode ${msg.mode}`);
      return send(socket, { type: "room_created", roomId, mode: msg.mode || "bomb" });
    }
    case "join_room": {
      const room = rooms.get(msg.roomId);
      if (!room) return send(socket, { type: "error", message: "room tidak ada" });
      room.players.push(socket);
      socket.roomId = msg.roomId;
      log(`<- ${from} gabung ${msg.roomId} (isi ${room.players.length})`);
      return send(socket, { type: "room_joined", roomId: msg.roomId });
    }
    case "ready": {
      const room = rooms.get(socket.roomId);
      if (!room) return send(socket, { type: "error", message: "belum ada room" });
      room.ready.add(from);
      log(`<- ${from} ready (${room.ready.size}/${room.players.length})`);
      send(socket, { type: "ready_ok" });
      if (room.players.length === 2 && room.ready.size === 2) {
        log(`match ${socket.roomId} dimulai`);
        for (const p of room.players) send(p, { type: "match_start", mode: room.mode });
      }
      return;
    }
    case "plant_bomb":
      log(`<- ${from} lapor: bom ditanam`);
      return send(socket, { type: "bomb_planted", by: from });
    case "hit": {
      const dmg = Math.min(Number(msg.damage) || 0, 200);
      log(`<- ${from} lapor: hit ${msg.target} damage ${dmg}`);
      return send(socket, { type: "hit_ok", target: msg.target, damage: dmg });
    }
    case "match_end": {
      const room = rooms.get(socket.roomId);
      if (!room) return send(socket, { type: "error", message: "match belum mulai" });
      const winner = accounts.get(from);
      const expGain = 2160, goldGain = 500;
      winner.exp += expGain; winner.gold += goldGain;
      winner.level = 1 + Math.floor(winner.exp / 5000);
      log(`<- ${from} lapor match selesai -> +${expGain} EXP total ${winner.exp} Lv${winner.level}`);
      for (const p of room.players) {
        send(p, { type: "result", winner: from, expGain, goldGain, totalExp: winner.exp, totalGold: winner.gold, level: winner.level });
      }
      rooms.delete(socket.roomId);
      return;
    }
    default:
      return send(socket, { type: "error", message: "paket tidak dikenal: " + msg.type });
  }
}

const server = http.createServer((req, res) => {
  res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" });
  res.end("Server WebSocket dummy Muse. Connect pakai client-pc.js lewat wss:// dengan kode akses.\n");
});

server.on("upgrade", (req, socket) => {
  const url = new URL(req.url, "http://localhost");
  if (url.searchParams.get("key") !== ACCESS_CODE) {
    log(`koneksi ditolak: kode akses salah dari ${req.socket.remoteAddress}`);
    socket.write("HTTP/1.1 403 Forbidden\r\n\r\n");
    socket.destroy();
    return;
  }
  const key = req.headers["sec-websocket-key"];
  const accept = crypto.createHash("sha1")
    .update(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest("base64");
  socket.write(
    "HTTP/1.1 101 Switching Protocols\r\n" +
    "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
    `Sec-WebSocket-Accept: ${accept}\r\n\r\n`
  );
  socket.username = null; socket.roomId = null;
  log(`client connect dari ${req.socket.remoteAddress}`);
  socket.on("data", (chunk) => decodeFrames(socket, chunk, (text) => {
    let msg; try { msg = JSON.parse(text); } catch { return; }
    handle(socket, msg);
  }));
  socket.on("error", () => {});
});

server.listen(PORT, "127.0.0.1", () => log(`jalan di ws://127.0.0.1:${PORT} (kode akses aktif)`));
