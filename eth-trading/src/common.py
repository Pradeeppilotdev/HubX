"""Shared plumbing: config, SQLite, per-source rate budgets, backoff, Graph + RPC clients."""
import json, logging, logging.handlers, os, random, sqlite3, threading, time, urllib.error, urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
LOGS = os.path.join(ROOT, "logs")
DB_PATH = os.path.join(DATA, "eth.db")
CHAIN = "ethereum"
UA = "hubx-eth-trading/0.1"

SUBGRAPHS = {  # official Uniswap Ethereum mainnet subgraphs (decentralized network)
    "v3": "5zvR82QoaXYFyDEKLZ9t6v9adgnptxYpKpSbxtgVENFV",
    "v2": "A3Np3RQbaBA6oKJgiwDJeo5T3zrYfGHPWFYayMwtNDum",
}
RPCS = ["https://ethereum-rpc.publicnode.com", "https://eth.drpc.org"]  # free public RPCs, no keys
HL_URL = "https://api.hyperliquid.xyz/info"

# Quote assets (pricing anchors). Lower number = stronger quote.
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
WBTC = "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599"
STABLES = {
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": "USDC",
    "0xdac17f958d2ee523a2206206994597c13d831ec7": "USDT",
    "0x6b175474e89094c44da98b954eedeac495271d0f": "DAI",
    "0x853d955acef822db058eb8505911ed77f175b99e": "FRAX",
    "0x4c9edd5852cd905f086c759e8383e09bff1e68b3": "USDe",
    "0x6c3ea9036406852006290770bedfcaba0e23a0e8": "PYUSD",
    "0x5f98805a4e8be255a32880fdec7f6728c6568ba0": "LUSD",
    "0x40d16fc0246ad3160ccc09b8d0d3a2cd28ae6c2f": "GHO",
    "0xf939e0a03fb07f59a73314e73794be0e57ac1b4e": "crvUSD",
    "0x0000000000085d4780b73119b644ae5ecd22b376": "TUSD",
    "0xdc035d45d973e3ec169d2276ddab16f1e407384f": "USDS",
    "0xc5f0f7b66764f6ec8c8dff7ba683102295e16409": "FDUSD",
    "0x8292bb45bf1ee4d140127049757c2e0ff06317ed": "RLUSD",
    "0x73a15fed60bf67631dc6cd7bc5b6e8da8190acf5": "USD0",
    "0x57ab1ec28d129707052df4df418d58a2d46d5f51": "sUSD",
    "0x8e870d67f660d95d5be530380d0ec0bd388289e1": "USDP",
    "0x6440f144b7e50d6a8439336510312d2f54beb01d": "BOLD",
}
STABLE_SYMBOLS = {"USDC", "USDT", "DAI", "FRAX", "USDE", "PYUSD", "LUSD", "GHO", "CRVUSD", "TUSD", "USDS",
                  "FDUSD", "RLUSD", "USD0", "SUSD", "USDP", "BOLD", "SUSDE", "SDAI", "SUSDS", "USDTB", "EURC", "EUROC", "EURCV", "EURE", "EURS", "EURT", "AEUR"}
QUOTE_RANK = {**{a: 0 for a in STABLES}, WETH: 1, WBTC: 2}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"


def is_stable(addr, symbol):
    return addr.lower() in STABLES or (symbol or "").upper() in STABLE_SYMBOLS


def load_env():
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def setup_logging(name="collector"):
    os.makedirs(LOGS, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(LOGS, f"{name}.log"), maxBytes=20_000_000, backupCount=5)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    h.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers = [h, logging.StreamHandler()]
    root.handlers[1].setFormatter(fmt)


def db():
    os.makedirs(DATA, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=60, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=60000")
    c.executescript(open(os.path.join(os.path.dirname(__file__), "schema.sql")).read())
    return c


def record_error(conn, job, source, msg):
    logging.getLogger(job).error("%s: %s", source, msg)
    conn.execute("INSERT INTO errors(job,source,message,ts) VALUES(?,?,?,?)", (job, source, str(msg)[:2000], now_iso()))


def kv_set(conn, k, v, source):
    conn.execute("INSERT OR REPLACE INTO kv(k,v,source,ts) VALUES(?,?,?,?)", (k, json.dumps(v), source, now_iso()))


def kv_get(conn, k, default=None):
    r = conn.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r["v"]) if r else default


class Budget:
    """Token bucket: one per source. Blocks until a request slot is free."""
    def __init__(self, per_sec, burst):
        self.rate, self.cap, self.tokens, self.t, self.lock = per_sec, burst, burst, time.monotonic(), threading.Lock()
        self.used = 0

    def take(self):
        while True:
            with self.lock:
                n = time.monotonic()
                self.tokens = min(self.cap, self.tokens + (n - self.t) * self.rate)
                self.t = n
                if self.tokens >= 1:
                    self.tokens -= 1
                    self.used += 1
                    return
                wait = (1 - self.tokens) / self.rate
            time.sleep(wait)


BUDGETS = {
    "graph": Budget(1.0, 3),          # gateway: also watch monthly query quota (see REPORT.md)
    "rpc:publicnode": Budget(4.0, 8),
    "rpc:drpc": Budget(2.0, 4),
    "hyperliquid": Budget(0.5, 2),
}


class SourceError(Exception):
    pass


def post_json(source, url, body, headers=None, retries=5, timeout=40):
    """POST with the source's rate budget and exponential backoff (+jitter, honours Retry-After)."""
    h = {"Content-Type": "application/json", "User-Agent": UA}
    h.update(headers or {})
    data = json.dumps(body).encode()
    last = None
    for attempt in range(retries):
        BUDGETS[source].take()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read()[:200]!r}"
            ra = e.headers.get("Retry-After") if e.headers else None
            if e.code in (400, 401, 403, 404) and attempt >= 1:
                break
            delay = float(ra) if ra and ra.isdigit() else min(60, 2 ** attempt) + random.random()
        except Exception as e:  # timeouts, resets, bad JSON
            last = f"{type(e).__name__}: {e}"
            delay = min(60, 2 ** attempt) + random.random()
        logging.getLogger(source).warning("attempt %d failed (%s); sleeping %.1fs", attempt + 1, last, delay)
        time.sleep(delay)
    raise SourceError(f"{source} failed after {retries} attempts: {last}")


def graph(protocol, query, variables=None):
    key = os.environ.get("GRAPH_API_KEY")
    if not key:
        raise SourceError("GRAPH_API_KEY missing from .env")
    url = f"https://gateway.thegraph.com/api/subgraphs/id/{SUBGRAPHS[protocol]}"
    for attempt in range(3):
        res = post_json("graph", url, {"query": query, "variables": variables or {}},
                        {"Authorization": "Bearer " + key})
        if "errors" not in res:
            return res["data"]
        msg = json.dumps(res["errors"])[:400]
        logging.getLogger("graph").warning("graphql error (%s): %s", protocol, msg)
        time.sleep(2 ** attempt + random.random())
    raise SourceError(f"graph {protocol} errors: {msg}")


def rpc(method, params):
    """Try each free public RPC in turn; each has its own budget."""
    errs = []
    for url in RPCS:
        src = "rpc:publicnode" if "publicnode" in url else "rpc:drpc"
        try:
            res = post_json(src, url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, retries=3)
            if "error" in res:
                raise SourceError(json.dumps(res["error"])[:300])
            return res["result"], src
        except SourceError as e:
            errs.append(f"{src}: {e}")
    raise SourceError("all RPCs failed: " + " | ".join(errs))
