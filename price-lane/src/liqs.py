#!/usr/bin/env python3
"""SPEC 4d: forward-only liquidation feed (Binance USD-M public forceOrder stream) -> same SQLite store.

Runs as its own small process (tmux "price-liqs"). stdlib-only websocket client.
Binance pushes at most one liquidation snapshot per symbol per second, so totals are a LOWER BOUND.
Coverage is tracked with one heartbeat row per minute the connection is alive; the lane only uses
24h liquidation totals once coverage over the last 24h is high enough (else WARMING_UP).
"""
import base64, json, logging, logging.handlers, os, socket, sqlite3, ssl, struct, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST, PATH, VENUE = "fstream.binance.com", "/market/ws/!forceOrder@arr", "binance"
KEEP_DAYS = 8

os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
log = logging.getLogger("price-liqs")
log.setLevel(logging.INFO)
logging.Formatter.converter = time.gmtime
_h = logging.handlers.RotatingFileHandler(os.path.join(ROOT, "logs", "liqs.log"), maxBytes=5_000_000, backupCount=3)
_h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%SZ"))
log.addHandler(_h)


def db():
    c = sqlite3.connect(os.path.join(ROOT, "data", "price_lane.sqlite"), timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS liqs(ts INTEGER, venue TEXT, symbol TEXT, coin TEXT, liq_side TEXT, qty REAL, price REAL, usd REAL);
    CREATE INDEX IF NOT EXISTS liqs_coin_ts ON liqs(coin, ts);
    CREATE TABLE IF NOT EXISTS liq_heartbeat(minute INTEGER PRIMARY KEY, venue TEXT);
    """)
    return c


def hl_coin(sym):
    """BTCUSDT -> BTC, 1000PEPEUSDT -> kPEPE (Hyperliquid's k-prefix), USDC-margined pairs too."""
    for q in ("USDT", "USDC"):
        if sym.endswith(q):
            base = sym[: -len(q)]
            if base.startswith("1000000"):
                return None
            return "k" + base[4:] if base.startswith("1000") else base
    return None


def send_frame(s, opcode, payload=b""):
    mask = os.urandom(4)
    n = len(payload)
    hdr = bytes([0x80 | opcode])
    hdr += bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else \
        bytes([0x80 | 127]) + struct.pack(">Q", n)
    s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def parse_frames(buf):
    """Pull complete frames off the front of buf (bytearray). Returns [(fin, opcode, payload)]; partial frames stay."""
    out = []
    while len(buf) >= 2:
        b0, b1 = buf[0], buf[1]
        n, i = b1 & 0x7F, 2
        if n == 126:
            if len(buf) < 4:
                break
            n, i = struct.unpack(">H", bytes(buf[2:4]))[0], 4
        elif n == 127:
            if len(buf) < 10:
                break
            n, i = struct.unpack(">Q", bytes(buf[2:10]))[0], 10
        if b1 & 0x80:
            i += 4  # servers don't mask; tolerate anyway
        if len(buf) < i + n:
            break
        out.append((b0 & 0x80, b0 & 0x0F, bytes(buf[i:i + n])))
        del buf[:i + n]
    return out


def connect():
    s = ssl.create_default_context().wrap_socket(socket.create_connection((HOST, 443), timeout=15), server_hostname=HOST)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(f"GET {PATH} HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
              f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: hubx-price-liqs/1\r\n\r\n".encode())
    head = b""
    while b"\r\n\r\n" not in head:
        d = s.recv(4096)
        if not d:
            raise ConnectionError("no handshake")
        head += d
    if b" 101 " not in head.split(b"\r\n")[0]:
        raise ConnectionError(head.split(b"\r\n")[0].decode(errors="replace"))
    rest = head.split(b"\r\n\r\n", 1)[1]
    s.settimeout(30)
    return s, bytearray(rest)


def run():
    c = db()
    s, buf = connect()
    log.info("connected %s%s", HOST, PATH)
    last_beat = n = 0
    pending = []
    msg = b""
    last_rx = time.time()
    while True:
        try:
            d = s.recv(65536)
            if not d:
                raise ConnectionError("socket closed")
            buf.extend(d)
            last_rx = time.time()
        except socket.timeout:
            if time.time() - last_rx > 600:  # Binance pings every ~3 min; 10 min of silence = dead link
                raise ConnectionError("no data or ping for 10 min")
        for fin, op, data in parse_frames(buf):
            if op == 9:
                send_frame(s, 10, data)
                continue
            if op == 10:
                continue
            if op == 8:
                raise ConnectionError("server close")
            msg = data if op in (1, 2) else msg + data
            if not fin:
                continue
            e, msg = json.loads(msg), b""
            o = e.get("o") if e.get("e") == "forceOrder" else None
            if o:
                qty, p = float(o.get("z") or o.get("q") or 0), float(o.get("ap") or o.get("p") or 0)
                # S=SELL: a long was liquidated; S=BUY: a short was liquidated
                pending.append((int(o["T"]), VENUE, o["s"], hl_coin(o["s"]), "long" if o["S"] == "SELL" else "short",
                                qty, p, qty * p))
                n += 1
        now = int(time.time() * 1000)
        if now - last_beat >= 60_000 or len(pending) >= 200:
            c.executemany("INSERT INTO liqs VALUES(?,?,?,?,?,?,?,?)", pending)
            c.execute("INSERT OR REPLACE INTO liq_heartbeat VALUES(?,?)", (now // 60_000, VENUE))
            if now - last_beat >= 60_000:
                c.execute("DELETE FROM liqs WHERE ts<?", (now - KEEP_DAYS * 86_400_000,))
                c.execute("DELETE FROM liq_heartbeat WHERE minute<?", ((now - KEEP_DAYS * 86_400_000) // 60_000,))
                if (now // 60_000) % 60 == 0:
                    log.info("alive: %d events since connect", n)
                last_beat = now
            c.commit()
            pending = []


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        log.warning("stream ended: %s", e)
        sys.exit(1)
