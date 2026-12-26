// Client headless: TIDAK ada interface, TIDAK ada gambar, TIDAK ada browser.
// Isinya cuma kirim dan terima paket JSON lewat socket.
// Inilah bentuk dasar semua bot GB: program kecil yang pura-pura jadi client.
const net = require("net");

const PORT = 8788;
const MATCHES = 3;

class HeadlessClient {
  constructor(name) {
    this.name = name;
    this.waiters = new Map(); // type -> [resolve]
    this.buffer = "";
  }

  connect() {
    return new Promise((resolve) => {
      this.socket = net.createConnection(PORT, "127.0.0.1", resolve);
      this.socket.on("data", (chunk) => {
        this.buffer += chunk.toString();
        let idx;
        while ((idx = this.buffer.indexOf("\n")) >= 0) {
          const line = this.buffer.slice(0, idx).trim();
          this.buffer = this.buffer.slice(idx + 1);
          if (!line) continue;
          const msg = JSON.parse(line);
          console.log(`[${this.name}] terima paket: ${line}`);
          const list = this.waiters.get(msg.type) || [];
          this.waiters.delete(msg.type);
          for (const fn of list) fn(msg);
        }
      });
    });
  }

  send(msg) {
    console.log(`[${this.name}] kirim paket:  ${JSON.stringify(msg)}`);
    this.socket.write(JSON.stringify(msg) + "\n");
  }

  waitFor(type) {
    return new Promise((resolve) => {
      const list = this.waiters.get(type) || [];
      list.push(resolve);
      this.waiters.set(type, list);
    });
  }

  async call(msg, replyType) {
    const waiting = this.waitFor(replyType);
    this.send(msg);
    return waiting;
  }

  close() { this.socket.end(); }
}

async function main() {
  // Dua akun: satu akun utama, satu dummy lawan. Keduanya program.
  const utama = new HeadlessClient("UTAMA");
  const dummy = new HeadlessClient("DUMMY");
  await utama.connect();
  await dummy.connect();

  await utama.call({ type: "hello", version: "1.0" }, "welcome");
  await dummy.call({ type: "hello", version: "1.0" }, "welcome");
  await utama.call({ type: "login", username: "akun_utama" }, "login_ok");
  await dummy.call({ type: "login", username: "akun_dummy" }, "login_ok");

  for (let i = 1; i <= MATCHES; i++) {
    console.log(`\n===== MATCH ${i} dari ${MATCHES} =====`);
    const room = await utama.call({ type: "create_room", mode: "bomb" }, "room_created");
    await dummy.call({ type: "join_room", roomId: room.roomId }, "room_joined");

    const startUtama = utama.waitFor("match_start");
    const startDummy = dummy.waitFor("match_start");
    utama.send({ type: "ready" });
    dummy.send({ type: "ready" });
    await Promise.all([startUtama, startDummy]);
    console.log("[BOT] match mulai, tanpa satu pun gambar digambar");

    // Dummy diam saja. Akun utama lapor tanam bom dan hit.
    await utama.call({ type: "plant_bomb" }, "bomb_planted");
    await utama.call({ type: "hit", target: "akun_dummy", damage: 100 }, "hit_ok");

    const result = await utama.call({ type: "match_end" }, "result");
    console.log(`[BOT] match ${i} selesai: EXP total ${result.totalExp}, level ${result.level}`);
  }

  console.log("\n[BOT] selesai. Semua itu terjadi tanpa browser, tanpa interface, tanpa gambar.");
  utama.close();
  dummy.close();
  process.exit(0);
}

main();
