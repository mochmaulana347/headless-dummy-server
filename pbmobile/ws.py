"""WebSocket client minimal (RFC 6455) tanpa dependensi luar.

Cukup untuk kebutuhan client headless PBMobile: teks + biner, masking,
ping/pong, close, dan TLS (wss://).
"""
import base64
import os
import socket
import ssl
import struct
import threading
import time
import urllib.parse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")
UA_MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148")


class WSError(Exception):
    pass


class WS:
    """Koneksi WebSocket. Callback dipanggil dari thread pembaca."""

    def __init__(self, url, on_text=None, on_binary=None, on_close=None, timeout=20.0,
                 user_agent=None):
        self.url = url
        self.on_text = on_text
        self.on_binary = on_binary
        self.on_close = on_close
        self.timeout = timeout
        self.user_agent = user_agent or UA
        self.sock = None
        self._buf = b""
        self._send_lock = threading.Lock()
        self._closed = False
        self._thread = None

    # ---- handshake ----
    def connect(self, retries=3):
        last = None
        for attempt in range(retries):
            try:
                return self._connect_once()
            except Exception as exc:
                last = exc
                try:
                    if self.sock:
                        self.sock.close()
                except Exception:
                    pass
                self.sock = None
                self._buf = b""
                if attempt + 1 < retries:
                    time.sleep(0.8 * (attempt + 1))
        raise last

    def _connect_once(self):
        u = urllib.parse.urlparse(self.url)
        if u.scheme not in ("ws", "wss"):
            raise WSError("skema URL harus ws/wss: " + self.url)
        host = u.hostname
        port = u.port or (443 if u.scheme == "wss" else 80)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query

        raw = socket.create_connection((host, port), timeout=self.timeout)
        if u.scheme == "wss":
            ctx = ssl.create_default_context()
            self.sock = ctx.wrap_socket(raw, server_hostname=host)
        else:
            self.sock = raw
        # selama handshake pakai timeout supaya tidak menggantung selamanya
        self.sock.settimeout(self.timeout)

        key = base64.b64encode(os.urandom(16)).decode()
        origin = ("https://" if u.scheme == "wss" else "http://") + host
        req = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Origin: %s\r\n"
            "User-Agent: %s\r\n"
            "Accept-Language: pt-BR,pt;q=0.9,id;q=0.8,en;q=0.7\r\n"
            "\r\n" % (path, host, key, origin, self.user_agent)
        )
        self.sock.sendall(req.encode())

        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WSError("koneksi ditutup saat handshake")
            data += chunk
            if len(data) > 65536:
                raise WSError("header handshake kepanjangan")
        head, _, rest = data.partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].decode("latin1")
        if " 101 " not in status:
            raise WSError("handshake gagal: " + status)
        self._buf = rest
        self.sock.settimeout(None)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    # ---- pembacaan frame ----
    def _read_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                return None
            self._buf += chunk
        out = self._buf[:n]
        self._buf = self._buf[n:]
        return out

    def _read_frame(self):
        hdr = self._read_exact(2)
        if hdr is None:
            return None
        b0, b1 = hdr[0], hdr[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            ext = self._read_exact(2)
            if ext is None:
                return None
            length = struct.unpack(">H", ext)[0]
        elif length == 127:
            ext = self._read_exact(8)
            if ext is None:
                return None
            length = struct.unpack(">Q", ext)[0]
        mask = b""
        if masked:
            mask = self._read_exact(4)
            if mask is None:
                return None
        payload = b""
        if length:
            payload = self._read_exact(length)
            if payload is None:
                return None
        if masked:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return fin, opcode, payload

    def _loop(self):
        reason = "koneksi ditutup"
        frag_op = None
        frag = b""
        try:
            while not self._closed:
                frame = self._read_frame()
                if frame is None:
                    break
                fin, opcode, payload = frame
                if opcode == 0x8:
                    reason = "close dari server"
                    try:
                        self._send_frame(0x8, payload[:2])
                    except Exception:
                        pass
                    break
                if opcode == 0x9:
                    try:
                        self._send_frame(0xA, payload)
                    except Exception:
                        pass
                    continue
                if opcode == 0xA:
                    continue
                if opcode in (0x1, 0x2):
                    frag_op = opcode
                    frag = payload
                elif opcode == 0x0:
                    frag += payload
                else:
                    continue
                if fin:
                    op, data = frag_op, frag
                    frag_op, frag = None, b""
                    if op == 0x1:
                        if self.on_text:
                            self.on_text(data.decode("utf-8", "replace"))
                    elif op == 0x2:
                        if self.on_binary:
                            self.on_binary(data)
        except Exception as exc:  # termasuk socket ditutup dari sisi kita
            reason = str(exc) or reason
        finally:
            self._closed = True
            try:
                if self.sock:
                    self.sock.close()
            except Exception:
                pass
            if self.on_close:
                self.on_close(reason)

    # ---- pengiriman ----
    def _send_frame(self, opcode, payload=b""):
        if self._closed or not self.sock:
            raise WSError("socket sudah ditutup")
        header = bytearray()
        header.append(0x80 | opcode)
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", length)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", length)
        mask = os.urandom(4)
        header += mask
        if payload:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self._send_lock:
            self.sock.sendall(bytes(header) + payload)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def send_bytes(self, data):
        self._send_frame(0x2, bytes(data))

    def close(self):
        if self._closed:
            return
        try:
            self._send_frame(0x8, struct.pack(">H", 1000))
        except Exception:
            pass
        self._closed = True
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass

    @property
    def connected(self):
        return bool(self.sock) and not self._closed
