// Client headless buat dijalankan dari PC kamu.
// Butuh Node.js versi 22 ke atas (WebSocket sudah bawaan, tanpa npm install).
//
// Cara pakai:
//   node client-pc.js wss://ALAMAT-TUNNEL KODE-AKSES
//
// Isinya cuma kirim/terima paket JSON. Tidak ada interface, tidak ada gambar.
const base = process.argv[2];
const code = process.argv[3];
const MATCHES = Number(process.argv[4] || 3);

if (!base || !code) {
  console.log("Cara pakai: node client-pc.js wss://ALAMAT-TUNNEL KODE-AKSES");
  process.exit(1);
}
const url = base.replace(/\/$/, "") + "/?key=" + encodeURIComponent(code);

class Client {
  constructor(name) { this.name = name; this.waiters = new Map(); }
  connect() {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(url);
      this.ws.onopen = () => { console.log(`[${this.name}] connect ke server`); resolve(); };
      this.ws.onerror = (e) => reject(new Error("gagal connect: " + (e.message || "cek URL/kode akses")));
      this.ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        console.log(`[${this.name}] terima: ${ev.data}`);
        const list = this.waiters.get(msg.type) || [];
        this.waiters.delete(msg.type);
        for (const fn of list) fn(msg);
      };
    });
  }
  send(msg) {
    console.log(`[${this.name}] kirim:  ${JSON.stringify(msg)}`);
    this.ws.send(JSON.stringify(msg));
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
  close() { this.ws.close(); }
}

async function main() {
  const utama = new Client("UTAMA");
  const dummy = new Client("DUMMY");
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
    const s1 = utama.waitFor("match_start");
    const s2 = dummy.waitFor("match_start");
    utama.send({ type: "ready" });
    dummy.send({ type: "ready" });
    await Promise.all([s1, s2]);
    console.log("[CLIENT] match mulai, tanpa gambar apa pun");
    await utama.call({ type: "plant_bomb" }, "bomb_planted");
    await utama.call({ type: "hit", target: "akun_dummy", damage: 100 }, "hit_ok");
    const r = await utama.call({ type: "match_end" }, "result");
    console.log(`[CLIENT] match ${i} selesai: EXP total ${r.totalExp}, gold ${r.totalGold}, level ${r.level}`);
  }
  console.log("\n[CLIENT] Beres. Semua komunikasi tadi cuma paket JSON lewat WebSocket.");
  utama.close(); dummy.close();
  process.exit(0);
}

main().catch((e) => { console.error(e.message); process.exit(1); });
