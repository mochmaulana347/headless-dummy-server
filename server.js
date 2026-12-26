// Server game dummy lokal. Bukan server game siapa pun.
// Tugasnya cuma satu: membuktikan server hanya menerima PAKET,
// tidak pernah melihat layar, karakter, atau interface pemain.
const net = require("net");

const PORT = 8788;
const accounts = new Map(); // username -> { exp, gold, level }
const rooms = new Map();    // roomId -> { mode, players: [socket, socket], ready: Set }
let roomSeq = 0;

function send(socket, msg) {
  socket.write(JSON.stringify(msg) + "\n");
}

function log(tag, text) {
  console.log(`[SERVER] ${tag} ${text}`);
}

const server = net.createServer((socket) => {
  socket.buffer = "";
  socket.username = null;
  socket.roomId = null;

  socket.on("data", (chunk) => {
    socket.buffer += chunk.toString();
    let idx;
    while ((idx = socket.buffer.indexOf("\n")) >= 0) {
      const line = socket.buffer.slice(0, idx).trim();
      socket.buffer = socket.buffer.slice(idx + 1);
      if (!line) continue;
      let msg;
      try { msg = JSON.parse(line); } catch { continue; }
      handle(socket, msg);
    }
  });
  socket.on("error", () => {});
});

function handle(socket, msg) {
  switch (msg.type) {
    case "hello": {
      // Handshake: client memperkenalkan diri, server balas welcome.
      log("<-", `hello dari client versi ${msg.version}`);
      send(socket, { type: "welcome", server: "dummy-local", heartbeatSec: 5 });
      break;
    }
    case "login": {
      if (!accounts.has(msg.username)) {
        accounts.set(msg.username, { exp: 0, gold: 0, level: 1 });
        log("  ", `akun dummy baru dibuat: ${msg.username}`);
      }
      socket.username = msg.username;
      const acc = accounts.get(msg.username);
      log("<-", `login ${msg.username} (EXP ${acc.exp}, gold ${acc.gold})`);
      send(socket, { type: "login_ok", username: msg.username, ...acc });
      break;
    }
    case "create_room": {
      const roomId = "room-" + (++roomSeq);
      rooms.set(roomId, { mode: msg.mode, players: [socket], ready: new Set() });
      socket.roomId = roomId;
      log("<-", `${socket.username} bikin room ${roomId} mode ${msg.mode}`);
      send(socket, { type: "room_created", roomId, mode: msg.mode });
      break;
    }
    case "join_room": {
      const room = rooms.get(msg.roomId);
      if (!room) return send(socket, { type: "error", message: "room tidak ada" });
      room.players.push(socket);
      socket.roomId = msg.roomId;
      log("<-", `${socket.username} gabung ${msg.roomId} (isi ${room.players.length} pemain)`);
      send(socket, { type: "room_joined", roomId: msg.roomId });
      break;
    }
    case "ready": {
      const room = rooms.get(socket.roomId);
      room.ready.add(socket.username);
      log("<-", `${socket.username} ready (${room.ready.size}/${room.players.length})`);
      send(socket, { type: "ready_ok" });
      if (room.ready.size === room.players.length && room.players.length === 2) {
        log("  ", `semua ready, match ${socket.roomId} dimulai`);
        for (const p of room.players) send(p, { type: "match_start", mode: room.mode });
      }
      break;
    }
    case "plant_bomb": {
      // Inti GB mode Bomb: server cuma terima laporan "bom ditanam".
      // Server tidak tahu dan tidak peduli ada gambar bom atau tidak.
      log("<-", `${socket.username} lapor: bom ditanam`);
      send(socket, { type: "bomb_planted" });
      break;
    }
    case "hit": {
      // Hit client-authoritative: client melapor kena, server percaya
      // selama angkanya masuk akal. Persis kelemahan yang dipakai bot GB.
      const dmg = Math.min(msg.damage, 200);
      log("<-", `${socket.username} lapor: hit ${msg.target} damage ${dmg}`);
      send(socket, { type: "hit_ok", target: msg.target, damage: dmg });
      break;
    }
    case "match_end": {
      const room = rooms.get(socket.roomId);
      const winner = accounts.get(socket.username);
      const expGain = 2160, goldGain = 500;
      winner.exp += expGain;
      winner.gold += goldGain;
      winner.level = 1 + Math.floor(winner.exp / 5000);
      log("<-", `${socket.username} lapor: match selesai, dia menang`);
      log("->", `hasil: +${expGain} EXP, +${goldGain} gold (total EXP ${winner.exp}, Lv${winner.level})`);
      for (const p of room.players) {
        send(p, { type: "result", winner: socket.username, expGain, goldGain, totalExp: winner.exp, level: winner.level });
      }
      rooms.delete(socket.roomId);
      break;
    }
    case "ping": {
      send(socket, { type: "pong" });
      break;
    }
  }
}

server.listen(PORT, "127.0.0.1", () => {
  log("  ", `server dummy jalan di 127.0.0.1:${PORT}`);
});
