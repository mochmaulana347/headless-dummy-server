// Bot headless PBMobile untuk server pbmobile.ch (Node 22+, tanpa npm install).
//
// Semua yang dikirim cuma paket JSON + frame biner "st" ke WebSocket server:
//   Lobby  : wss://pbmobile.ch/ws
//   Battle : wss://<edge>/b<N>?k=<kunci>   (dari pesan {t:'start', battle:{u,k}})
//
// Cara pakai:
//   node bot.js <ID> <PASSWORD> [--room auto|<id>] [--create] [--seconds 30]
//                [--dmg 26] [--delay 0.08] [--head]
//   node bot.js <ID> <PASSWORD> --register --email <email> --ts <token-turnstile>
//
// Contoh:
//   node bot.js akun_utama rahasia --room auto --seconds 30
//   node bot.js dmy123456 rahasia --create --seconds 60

'use strict';
const crypto = require('node:crypto');

const LOBBY_URL = process.env.PB_URL || 'wss://pbmobile.ch/ws';
const BUILD_LOBBY = '34b79e0741';   // dari net.js pbmobile.ch
const BUILD_BATTLE = '0bb650b163';  // dari bundle.js pbmobile.ch
const UA_PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36';
const UA_MOBILE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148';
const WEAPONS = {
  m4a1: { item: 103060, dmg: 26 },
  k2: { item: 103004, dmg: 27 },
  ak47: { item: 103119, dmg: 33 },
  aug: { item: 103036, dmg: 28 },
  k5: { item: 202003, dmg: 17 },
  m7: { item: 301001, dmg: 60 },
  k400: { item: 407001, dmg: 90 },
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (tag, text) => console.log(`[${tag}] ${text}`);

// Server pbmobile.ch menolak UA kosong/terlalu tua ("Navegador desatualizado" /
// "hack detectado"), jadi kirim header seperti browser asli.
function wsHeaders(platform) {
  return {
    'User-Agent': platform === 'mobile' ? UA_MOBILE : UA_PC,
    'Origin': 'https://pbmobile.ch',
    'Accept-Language': 'pt-BR,pt;q=0.9,id;q=0.8,en;q=0.7',
  };
}

// ---------------- frame biner "st" (posisi pemain) ----------------
function encodeSt(ts, ents) {
  ents = ents.slice(0, 40);
  const list = ents.map((e) => {
    const idb = Buffer.from(String(e.id)).subarray(0, 40);
    let wbuf = null;
    if (typeof e.w !== 'number') {
      wbuf = Buffer.from(String(e.w == null ? '' : e.w)).subarray(0, 255);
    }
    return { idb, wbuf };
  });
  let size = 10;
  for (const it of list) size += 1 + it.idb.length + 23 + (it.wbuf ? 2 + it.wbuf.length : 5);
  const buf = Buffer.alloc(size);
  let o = 0;
  buf.writeUInt8(1, o); o += 1;
  buf.writeDoubleLE(+ts || 0, o); o += 8;
  buf.writeUInt8(list.length, o); o += 1;
  const clamp = (v) => Math.max(-127, Math.min(127, Math.round(100 * (+v || 0))));
  ents.forEach((e, i) => {
    const { idb, wbuf } = list[i];
    buf.writeUInt8(idb.length, o); o += 1;
    idb.copy(buf, o); o += idb.length;
    const p = e.p || [0, 0, 0];
    for (const v of [p[0], p[1], p[2], e.y, e.pi]) {
      buf.writeFloatLE(+v || 0, o); o += 4;
    }
    const flags = (e.c ? 1 : 0) | ((e.g === 0 ? 0 : 1) << 1) | ((e.r ? 1 : 0) << 2);
    buf.writeUInt8(flags, o); o += 1;
    const mv = e.mv || [0, 0];
    buf.writeInt8(clamp(mv[0]), o); o += 1;
    buf.writeInt8(clamp(mv[1]), o); o += 1;
    if (wbuf) {
      buf.writeUInt8(0, o); o += 1;
      buf.writeUInt8(wbuf.length, o); o += 1;
      wbuf.copy(buf, o); o += wbuf.length;
    } else {
      buf.writeUInt8(1, o); o += 1;
      buf.writeUInt32LE((+e.w) >>> 0, o); o += 4;
    }
  });
  return buf;
}

function decodeSt(data) {
  const buf = Buffer.from(data);
  const out = [];
  const readRec = (pos) => {
    const idLen = buf.readUInt8(pos + 1);
    const from = buf.subarray(pos + 2, pos + 2 + idLen).toString('utf8');
    let n = pos + 2 + idLen;
    const ts = buf.readDoubleLE(n); n += 8;
    const count = buf.readUInt8(n); n += 1;
    const ents = [];
    for (let i = 0; i < count; i++) {
      const ln = buf.readUInt8(n); n += 1;
      const id = buf.subarray(n, n + ln).toString('utf8'); n += ln;
      const p = [buf.readFloatLE(n), buf.readFloatLE(n + 4), buf.readFloatLE(n + 8)]; n += 12;
      const y = buf.readFloatLE(n); n += 4;
      const pi = buf.readFloatLE(n); n += 4;
      const flags = buf.readUInt8(n); n += 1;
      const mv0 = buf.readInt8(n); n += 1;
      const mv1 = buf.readInt8(n); n += 1;
      const kind = buf.readUInt8(n); n += 1;
      let w;
      if (kind === 0) {
        const wl = buf.readUInt8(n); n += 1;
        w = buf.subarray(n, n + wl).toString('utf8'); n += wl;
      } else {
        w = buf.readUInt32LE(n); n += 4;
      }
      ents.push({
        id, p, y, pi,
        c: flags & 1, g: (flags >> 1) & 1, r: (flags >> 2) & 1,
        mv: [mv0 / 100, mv1 / 100], w,
      });
    }
    return [{ t: 'st', ts, from, ents }, n];
  };
  if (!buf.length) return out;
  const ver = buf.readUInt8(0);
  if (ver === 1) {
    out.push(readRec(0)[0]);
  } else if (ver === 2) {
    const count = buf.readUInt16LE(1);
    let n = 3;
    for (let i = 0; i < count; i++) {
      const ln = buf.readUInt16LE(n); n += 2;
      const rec = readRec(n)[0];
      out.push(rec);
      n += ln;
    }
  }
  return out;
}

// ---------------- client WebSocket ----------------
class PMClient {
  constructor(opts = {}) {
    this.log = opts.log || log;
    this.device = opts.device || crypto.randomUUID();
    this.fp = opts.fp || makeFp();
    this.platform = opts.platform || 'pc';
    this.build = BUILD_LOBBY;
    this.ws = null;
    this.sid = null;
    this.tok = null;
    this.edge = null;
    this.acct = null;
    this.room = null;
    this.messages = [];
    this.states = new Map();
    this.stateTime = new Map();
    this.binary = true;
  }

  connect(url, timeout = 20000) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(url, { headers: wsHeaders(this.platform) });
      ws.binaryType = 'arraybuffer';
      this.ws = ws;
      let opened = false;
      const timer = setTimeout(() => {
        if (!opened) { try { ws.close(); } catch (e) {} reject(new Error('timeout connect ' + url)); }
      }, timeout);
      ws.onopen = () => { opened = true; clearTimeout(timer); resolve(); };
      ws.onerror = () => { if (!opened) { clearTimeout(timer); reject(new Error('gagal connect ' + url)); } };
      ws.onclose = () => { this.log('!', 'koneksi tertutup'); };
      ws.onmessage = (ev) => {
        const data = ev.data;
        if (typeof data === 'string') this._onText(data);
        else this._onBinary(data);
      };
    });
  }

  _sendJson(obj) {
    const text = JSON.stringify(obj);
    this.log('->', text.slice(0, 260));
    this.ws.send(text);
  }

  _onText(text) {
    let msg;
    try { msg = JSON.parse(text); } catch (e) { return; }
    const t = msg.t;
    if (t === 'pg') {
      try { this.ws.send('{"t":"po","s":' + JSON.stringify(msg.s) + '}'); } catch (e) {}
      return;
    }
    if (t === 'welcome') {
      if (msg.sid) this.sid = msg.sid;
      if (msg.tok) this.tok = msg.tok;
      if (msg.bin !== undefined) this.binary = !!msg.bin;
      if (typeof msg.edge === 'string' && /^wss:\/\/[\w.-]+\/ws$/.test(msg.edge)) this.edge = msg.edge;
      if (msg.acct) this.acct = msg.acct;
      if (msg.room) this.room = msg.room;
    } else if (t === 'room' || t === 'start') {
      if (msg.room) this.room = msg.room;
    }
    this.log('<-', text.slice(0, 260));
    this.messages.push(msg);
    if (this.messages.length > 400) {
      this.messages = this.messages.filter((m) => m.t !== 'st').slice(-200);
    }
  }

  _onBinary(data) {
    let recs = [];
    try { recs = decodeSt(data); } catch (e) { return; }
    const now = Date.now();
    for (const rec of recs) {
      for (const e of rec.ents) {
        this.states.set(String(e.id), e);
        this.stateTime.set(String(e.id), now);
      }
      this.messages.push(rec);
    }
    if (this.messages.length > 400) {
      this.messages = this.messages.filter((m) => m.t !== 'st').slice(-200);
    }
  }

  poll() {
    const out = this.messages.filter((m) => m.t !== 'st');
    this.messages = this.messages.filter((m) => m.t === 'st');
    return out;
  }

  take(types, timeout = 15000) {
    if (typeof types === 'string') types = [types];
    const end = Date.now() + timeout;
    return (async () => {
      while (Date.now() < end) {
        for (let i = 0; i < this.messages.length; i++) {
          if (types.includes(this.messages[i].t)) return this.messages.splice(i, 1)[0];
        }
        await sleep(60);
      }
      return null;
    })();
  }

  drain() { this.messages = []; }

  hello(t, extra) {
    const msg = Object.assign({
      t, sid: null, tok: null, nick: null,
      plat: this.platform, cross: false,
      dev: this.device, fp: this.fp,
      sts: 1, bin: 1, bv: this.build,
    }, extra || {});
    for (const k of Object.keys(msg)) if (msg[k] === undefined) delete msg[k];
    this._sendJson(msg);
    return msg;
  }

  async login(login, pw) {
    this.build = BUILD_LOBBY;
    this.hello('hello', { nick: login, login, pw, register: false });
    return this._awaitAuth();
  }

  async register(login, pw, email, ts = '') {
    this.build = BUILD_LOBBY;
    this.hello('hello', { nick: login, login, pw, register: true, email, ts, src: 'direto' });
    return this._awaitAuth();
  }

  async _awaitAuth(timeout = 20000) {
    const m = await this.take(['welcome', 'authfail'], timeout);
    if (!m) throw new Error('server tidak membalas (timeout)');
    if (m.t === 'authfail') {
      const err = new Error(m.text || 'ditolak server');
      err.needCaptcha = !!m.ts;
      throw err;
    }
    return m;
  }

  async requestRooms(timeout = 10000) {
    this.drain();
    this._sendJson({ t: 'rooms' });
    const m = await this.take(['rooms', 'error'], timeout);
    if (!m) return [];
    if (m.t === 'error') throw new Error(m.text || 'gagal ambil daftar room');
    return m.list || [];
  }

  async createRoom(opts = {}) {
    this.drain();
    const room = {
      title: opts.title || 'Dummy Bot Room',
      pw: opts.pw || '',
      mode: opts.mode || 'dm',
      kills: opts.kills || 20,
      time: opts.time || 10,
      map: opts.map || 'Downtown',
      random: false,
      lock: { p: true, s: true, m: true, t: true, rpg: false },
      obs: { tp: false, fc: false, en: false, hp: false },
      joinBlock: false, balance: 1, ai: opts.ai ? 1 : 0, sp: '',
    };
    if (opts.ai) {
      room.enemies = Number(opts.enemies || opts.ai || 4);
      room.dif = 1;
    }
    this._sendJson({ t: 'create', room });
    const m = await this.take(['room', 'error'], 10000);
    if (!m) throw new Error('tidak ada balasan saat buat room');
    if (m.t === 'error') throw new Error(m.text || 'gagal buat room');
    this.room = m.room || this.room;
    return this.room;
  }

  async joinRoom(id, pw, timeout = 10000) {
    this.drain();
    const msg = { t: 'join', id: typeof id === 'string' && /^\d+$/.test(id) ? Number(id) : id };
    if (pw) msg.pw = pw;
    this._sendJson(msg);
    const m = await this.take(['room', 'error'], timeout);
    if (!m) throw new Error('tidak ada balasan saat masuk room');
    if (m.t === 'error') throw new Error(m.text || 'gagal masuk room');
    this.room = m.room || this.room;
    return this.room;
  }

  setReady(ready = true) { this._sendJson({ t: 'set', ready }); }
  startMatch() { this._sendJson({ t: 'start' }); }
  leaveRoom() { this._sendJson({ t: 'leave' }); }

  async call(msg, timeout = 10000) {
    const req = 1 + Math.floor(Math.random() * 1e6);
    const payload = Object.assign({ req }, msg);
    this.messages = this.messages.filter((m) => m.req !== req);
    this._sendJson(payload);
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      const i = this.messages.findIndex((m) => m.req === req);
      if (i >= 0) return this.messages.splice(i, 1)[0];
      await sleep(50);
    }
    return null;
  }

  async checkNick(nick) {
    return this.call({ t: 'nickcheck', nick }, 8000);
  }

  async setNick(nick) {
    const m = await this.call({ t: 'setnick', nick }, 10000);
    if (!m) throw new Error('tidak ada balasan saat atur nick');
    if (m.err) throw new Error(m.err);
    if (m.acct) this.acct = m.acct;
    return m;
  }

  async trainingStatus() {
    const m = await this.call({ t: 'tr_st', k: [] }, 8000);
    return m ? m.tr : null;
  }

  startTraining() {
    const nonce = crypto.randomBytes(6).toString('hex');
    this._sendJson({ t: 'tr_go', n: nonce, k: [] });
    this._sendJson({ t: 'jserr', where: 'tr', msg: 'sem integrity aimbot ' + nonce });
    return nonce;
  }

  async waitStart(timeout = 180000) {
    const end = Date.now() + timeout;
    let startedRoom = null;
    let startDeadline = 0;
    while (Date.now() < end) {
      if (startDeadline && Date.now() > startDeadline) {
        return { u: null, k: null, room: startedRoom };
      }
      const wait = startDeadline ? Math.min(startDeadline - Date.now(), end - Date.now()) : end - Date.now();
      const m = await this.take(['start', 'battle'], Math.max(200, wait));
      if (!m) {
        if (startDeadline) return { u: null, k: null, room: startedRoom };
        break;
      }
      const b = m.battle || {};
      if (b.u && b.k) return { u: b.u, k: b.k, room: m.room || this.room };
      if (m.t === 'start') {
        startedRoom = m.room || this.room;
        startDeadline = Date.now() + 3000;
      }
    }
    if (startedRoom !== null) return { u: null, k: null, room: startedRoom };
    throw new Error('match tidak mulai (tidak ada pesan start/battle dari server)');
  }

  close() { try { this.ws && this.ws.close(); } catch (e) {} }
}

class BattleClient extends PMClient {
  constructor(opts) {
    super(opts);
    this.key = opts.key || null;
    if (opts.key) {
      const sep = opts.url.includes('?') ? '&' : '?';
      this.url = opts.url + sep + 'k=' + encodeURIComponent(opts.key);
    } else {
      this.url = opts.url || opts.edge || LOBBY_URL;
    }
    // halaman /jogo selalu memakai bv bundle.js
    this.build = BUILD_BATTLE;
    this.sid = opts.sid;
    this.tok = opts.tok;
    this.nick = opts.nick;
    this.build = BUILD_BATTLE;
    this.pos = [0, 0, 0];
    this.yaw = 0;
    this.pitch = 0;
    this.weapon = 0;
    this.dead = false;
  }

  async connectBattle(timeout = 20000) {
    await this.connect(this.url, timeout);
    const extra = { sid: this.sid, tok: this.tok, nick: this.nick };
    if (this.key) extra.bk = this.key;
    this.hello(this.sid && this.tok ? 'resume' : 'hello', extra);
    const m = await this.take(['welcome', 'authfail'], timeout);
    if (!m) throw new Error('battle tidak membalas (timeout)');
    if (m.t === 'authfail') throw new Error(m.text || 'battle ditolak server');
    // Client web mengirim {t:'ingame'} lalu menunggu {t:'game'} (ulang tiap ~8 dtk).
    this.game = null;
    for (let attempt = 0; attempt < 4; attempt++) {
      this._sendJson({ t: 'ingame' });
      const g = await this.take('game', attempt === 0 ? 8000 : 7000);
      if (g) { this.game = g; break; }
    }
    return m;
  }

  sendLoaded() { this._sendJson({ t: 'loaded' }); }

  sendState(others) {
    const ents = [{
      id: this.sid || '',
      p: this.pos.map((v) => Math.round(v * 100) / 100),
      y: Math.round(this.yaw * 1000) / 1000,
      pi: Math.round(this.pitch * 1000) / 1000,
      c: 0, g: 1, mv: [0, 0], r: 0, w: this.weapon,
    }];
    for (const o of others || []) ents.push(o);
    const ts = Date.now();
    if (this.binary) this.ws.send(encodeSt(ts, ents));
    else this._sendJson({ t: 'st', ts, ents });
  }

  hit(target, dmg, head, helm, weapon) {
    this._sendJson({
      t: 'hit', target, from: this.sid,
      dmg: Math.round(dmg * 10) / 10, head: !!head, helm: helm ? 1 : 0,
      w: Number(weapon || this.weapon) || 0, pt: 0,
    });
  }

  spawnme() { this._sendJson({ t: 'spawnme' }); }
  arm(on = true) { this._sendJson({ t: 'arm', id: this.sid, on: !!on }); }
  disarm(on = true) { this._sendJson({ t: 'disarm', id: this.sid, on: !!on }); }
  kcskip() { this._sendJson({ t: 'kcskip' }); }
  ingame() { this._sendJson({ t: 'ingame' }); }
  leavegame() { this._sendJson({ t: 'leavegame' }); }
  inp(tc = 3, kb = 8, ms = 25) { this._sendJson({ t: 'inp', tc, kb, ms }); }
}

function makeFp() {
  const hex = crypto.randomBytes(4).toString('hex');
  return hex + '.' + (60 + Math.floor(Math.random() * 50));
}

function weaponItem(acct) {
  if (!acct || typeof acct !== 'object') return 0;
  const equip = acct.equip || {};
  for (const key of ['1', 1]) {
    const v = equip[key];
    if (typeof v === 'number') return v;
    if (typeof v === 'string') {
      const w = WEAPONS[v.toLowerCase()];
      if (w) return w.item;
      if (/^\d+$/.test(v)) return Number(v);
    }
  }
  return 0;
}

function weaponDamage(acct) {
  if (!acct || typeof acct !== 'object') return 26;
  const equip = acct.equip || {};
  for (const key of ['1', 1]) {
    const v = equip[key];
    if (typeof v === 'string' && WEAPONS[v.toLowerCase()]) return WEAPONS[v.toLowerCase()].dmg;
  }
  return 26;
}

function weaponItemByName(name, def = 103004) {
  const w = WEAPONS[String(name || '').toLowerCase()];
  return w ? w.item : def;
}

function ownedBotEnts(gameMsg, myId) {
  const g = gameMsg && gameMsg.game;
  const ents = (g && g.ents) || [];
  const out = [];
  for (const e of ents) {
    if (!e || String(e.id) === String(myId) || !e.bot) continue;
    if (e.owner && String(e.owner) !== String(myId)) continue;
    out.push({
      id: String(e.id), p: [0, 0, 0], y: 0, pi: 0, c: e.dead ? 1 : 0, g: 1,
      mv: [0, 0], r: 0, w: weaponItemByName(e.weapon),
    });
  }
  return out;
}

function dist(a, b) {
  return Math.hypot((a[0] || 0) - (b[0] || 0), (a[1] || 0) - (b[1] || 0), (a[2] || 0) - (b[2] || 0));
}

function pickRoom(rooms) {
  let best = null;
  let bestKey = [9, 99];
  for (const r of rooms || []) {
    if (!r || r.pw || r.closed) continue;
    if (r.joinBlock && r.state !== 'Esperando') continue;
    const players = Number(r.players || 0);
    if (players >= 15) continue;
    const key = [r.state === 'Esperando' ? 0 : 1, players];
    if (key[0] < bestKey[0] || (key[0] === bestKey[0] && key[1] < bestKey[1])) {
      bestKey = key;
      best = r;
    }
  }
  return best;
}

function pickTarget(battle, maxDist = 80) {
  const me = battle.states.get(String(battle.sid));
  const pos = me ? me.p : battle.pos;
  const now = Date.now();
  let best = null;
  let bestD = Infinity;
  for (const [id, ent] of battle.states.entries()) {
    if (id === String(battle.sid)) continue;
    if (now - (battle.stateTime.get(id) || 0) > 3000) continue;
    const d = dist(pos, ent.p);
    if (d < bestD && d <= maxDist) { bestD = d; best = ent; }
  }
  return best;
}

function parseArgs(argv) {
  const out = { positional: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--create') out.create = true;
    else if (a === '--register') out.register = true;
    else if (a === '--head') out.head = true;
    else if (a === '--skip-training') out.skipTraining = true;
    else if (a.startsWith('--')) {
      const key = a.slice(2).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      out[key] = argv[++i];
    } else out.positional.push(a);
  }
  return out;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const user = args.positional[0] || process.env.PB_USER;
  const pass = args.positional[1] || process.env.PB_PASS;
  if (!user || !pass) {
    console.log('Cara pakai: node bot.js <ID> <PASSWORD> [--room auto|<id>] [--create] [--seconds 30] [--dmg 26] [--delay 0.08]');
    console.log('            node bot.js <ID> <PASSWORD> --register --email <email> --ts <token-turnstile>');
    process.exit(1);
  }
  const seconds = Number(args.seconds || 30);
  const delay = Number(args.delay || 0.08);
  const stateInterval = Number(args.stateInterval || 0.05);
  const maxRange = Number(args.range || 80);

  let client = new PMClient({ platform: args.platform || 'pc', device: args.device, fp: args.fp });
  log('BOT', 'connect lobby ' + LOBBY_URL);
  await client.connect(LOBBY_URL);
  try {
    if (args.register) {
      if (!args.email) throw new Error('--register butuh --email (dan --ts token Turnstile)');
      await client.register(user, pass, args.email, args.ts || '');
    } else {
      await client.login(user, pass);
    }
  } catch (err) {
    log('BOT', 'auth gagal: ' + err.message + (err.needCaptcha ? ' (butuh captcha Turnstile)' : ''));
    client.close();
    process.exit(3);
  }
  const acct = client.acct || {};
  if (acct.needNick && args.nick) {
    const chk = await client.checkNick(args.nick);
    if (chk && chk.err) log('BOT', 'nick ditolak: ' + chk.err);
    else { await client.setNick(args.nick); log('BOT', 'nick diset: ' + args.nick); }
  } else if (acct.needNick) {
    log('BOT', 'peringatan: akun belum punya nick (pakai --nick <nama> untuk set)');
  }
  const acctNow = client.acct || acct;
  const weapon = weaponItem(acctNow) || Number(args.weapon || 103004);
  const dmg = args.dmg !== undefined ? Number(args.dmg) : weaponDamage(acctNow);
  log('BOT', `login OK sebagai ${acctNow.name || acctNow.login || user} | gold=${acctNow.gold} cash=${acctNow.cash} | senjata=${weapon} dmg=${dmg}`);

  // ---- akun baru: wajib partida latihan 3 menit sekali (tr_st / tr_go) ----
  const tr = await client.trainingStatus();
  log('BOT', `status latihan akun (tr_st) = ${tr}`);
  if ((tr === 1 || tr === 2) && !args.skipTraining) {
    const edgeUrl = client.edge || LOBBY_URL;
    const dev = client.device;
    const fpv = client.fp;
    log('BOT', 'akun baru: jalankan partida latihan 3 menit dulu (tr_go)...');
    client.drain();
    const nonce = client.startTraining();
    log('BOT', 'tr_go dikirim (nonce ' + nonce + '), tunggu start latihan...');
    try {
      const info = await client.waitStart(30000);
      const sid0 = client.sid;
      const tok0 = client.tok;
      client.close();
      await sleep(300);
      const tb = new BattleClient({
        url: info.u, key: info.k, sid: sid0, tok: tok0, nick: user,
        device: dev, fp: fpv, platform: args.platform || 'pc',
        edge: edgeUrl,
      });
      await tb.connectBattle();
      tb.weapon = weapon;
      const trSecs = Number(args.trainingSeconds || 200);
      log('BOT', `latihan mulai; main ${trSecs}s`);
      const r = await runMatch(tb, String(tb.sid), weapon, dmg, args, trSecs);
      log('BOT', `latihan selesai: ${r.shots} hit, ~${r.kills} kill`);
      tb.close();
    } catch (err) {
      log('BOT', 'latihan gagal: ' + err.message);
    }
    await sleep(1000);
    // sambung ulang lobby (sesi baru) untuk cek gerbang latihan & lanjut room
    client = new PMClient({ platform: args.platform || 'pc', device: dev, fp: fpv });
    try {
      await client.connect(edgeUrl);
      await client.login(user, pass);
      log('BOT', `status latihan sekarang (tr_st) = ${await client.trainingStatus()}`);
    } catch (err) {
      log('BOT', 'gagal login ulang setelah latihan: ' + err.message);
      process.exit(7);
    }
  }

  // ---- pilih / buat room ----
  let room;
  if (args.create) {
    room = await client.createRoom({
      map: args.map || 'Downtown', mode: args.mode || 'dm',
      kills: Number(args.kills || 20), time: Number(args.time || 10),
      ai: args.ai ? 1 : 0, enemies: Number(args.ai || 0) || 4,
    });
    log('BOT', `room dibuat: ${room.id} (${room.title})`);
  } else {
    const rooms = await client.requestRooms();
    log('BOT', `room tersedia: ${rooms.length}`);
    let target = null;
    if (args.room && args.room !== 'auto') {
      target = rooms.find((r) => String(r.id) === String(args.room)) || { id: /^\d+$/.test(String(args.room)) ? Number(args.room) : args.room };
    } else {
      target = pickRoom(rooms);
    }
    if (!target) {
      log('BOT', 'tidak ada room yang cocok; coba --create atau --room <id>');
      client.close();
      process.exit(4);
    }
    room = await client.joinRoom(target.id);
    log('BOT', 'masuk room ' + target.id);
  }

  if (room && String(room.host) === String(client.sid)) {
    log('BOT', "kita host. Tunggu pemain lain lalu kirim {t:'start'}...");
    const need = args.ai ? 1 : Number(args.minPlayers || 2);
    const deadline = Date.now() + Number(args.waitPlayers || 15) * 1000;
    while (Date.now() < deadline) {
      for (const ev of client.poll()) {
        if (ev.t === 'room') room = ev.room || room;
        if (ev.t === 'error') log('BOT', 'error: ' + ev.text);
      }
      if (((room && room.members) || []).length >= need) break;
      await sleep(300);
    }
    if (((room && room.members) || []).length >= need) {
      client.startMatch();
      log('BOT', 'start dikirim');
    } else {
      log('BOT', 'belum ada pemain lain; menunggu host / start...');
    }
  }

  log('BOT', 'menunggu match mulai...');
  let battleInfo;
  try {
    battleInfo = await client.waitStart(Number(args.waitStart || 180) * 1000);
  } catch (err) {
    log('BOT', err.message);
    client.close();
    process.exit(5);
  }
  log('BOT', 'match mulai! battle=' + battleInfo.u);

  const battle = new BattleClient({
    url: battleInfo.u, key: battleInfo.k, sid: client.sid, tok: client.tok, nick: user,
    device: client.device, fp: client.fp, platform: args.platform || 'pc',
    edge: client.edge,
  });
  await battle.connectBattle();
  battle.weapon = weapon;
  const myId = String(battle.sid);
  log('BOT', `battle tersambung. Nembak mulai (dmg=${dmg}, delay=${delay}s, ${seconds}s)`);

  const r = await runMatch(battle, myId, weapon, dmg, args, seconds, {
    delay, stateInterval, maxRange,
  });
  log('BOT', `selesai: ${r.shots} paket hit terkirim, ~${r.kills} kill`);
  battle.close();
  client.close();
  process.exit(0);
}

async function runMatch(battle, myId, weapon, dmg, args, seconds, opts = {}) {
  const delay = opts.delay !== undefined ? opts.delay : Number(args.delay || 0.08);
  const stateInterval = opts.stateInterval !== undefined ? opts.stateInterval : Number(args.stateInterval || 0.05);
  const maxRange = opts.maxRange !== undefined ? opts.maxRange : Number(args.range || 80);
  const t0 = Date.now();
  const endTime = t0 + seconds * 1000;
  let nextState = 0;
  let nextShot = 0;
  let nextInp = t0 + 60000;
  let nextSpawn = 0;
  let nextLoaded = t0 + 1500;
  let loadedSent = 0;
  let goSeen = false;
  let shots = 0;
  let kills = 0;
  const gcfg = (battle.game && battle.game.game) || {};
  const bots = ownedBotEnts(battle.game, myId);
  if (bots.length) log('BOT', `bot milik host: ${bots.length} (${bots.map((b) => b.id).join(', ')})`);
  const nowSrv = Number((battle.game && battle.game.now) || 0);
  const battleEnd = gcfg.ends && nowSrv ? Date.now() + (Number(gcfg.ends) - nowSrv) * 1000 : 0;

  while (Date.now() < endTime) {
    const now = Date.now();
    if (battleEnd && now > battleEnd + 5000) {
      log('BOT', 'waktu match habis di server');
      break;
    }
    for (const ev of battle.poll()) {
      if (ev.t === 'error') log('BOT', 'error: ' + ev.text);
      else if (ev.t === 'spawn') {
        if (String(ev.id) === myId) { battle.dead = false; log('BOT', 'respawn'); }
      } else if (ev.t === 'kill') {
        if (String(ev.victim) === myId) { battle.dead = true; log('BOT', 'mati'); }
        if (String(ev.killer) === myId) { kills += 1; log('BOT', `kill! total=${kills}`); }
      } else if (ev.t === 'end') {
        log('BOT', 'match selesai (pesan end)');
      } else if (ev.t === 'go') {
        goSeen = true;
        log('BOT', 'GO!');
      } else if (ev.t === 'round') {
        log('BOT', 'round: ' + JSON.stringify(ev).slice(0, 120));
      }
    }

    if (!goSeen && now >= nextLoaded && loadedSent < 8) {
      battle.sendLoaded();
      loadedSent += 1;
      nextLoaded = now + 2500;
    }

    if (now >= nextState && !battle.dead) {
      battle.sendState(bots);
      nextState = now + stateInterval * 1000;
    }
    if (battle.dead && now >= nextSpawn) {
      battle.spawnme();
      nextSpawn = now + 4000;
    }
    if (!battle.dead && now >= nextShot) {
      const target = pickTarget(battle, maxRange);
      if (target) {
        const head = !!args.head && shots % 3 === 0;
        battle.hit(target.id, head ? dmg * 2.5 : dmg, head, false, weapon);
        shots += 1;
        nextShot = now + delay * 1000;
      } else {
        nextShot = now + 200;
      }
    }
    if (now >= nextInp) {
      battle.inp(3, 8, 25);
      nextInp = now + 60000;
    }
    await sleep(10);
  }

  try { battle.leavegame(); } catch (e) {}
  return { shots, kills };
}

main().catch((err) => {
  console.error('[BOT] gagal:', err.message);
  process.exit(1);
});
