"""Single scheduler process: one rate budget per source across all collectors.
derivatives every 5 min · pot (GMGN discovery + picker + rotation) hourly · tracking + signals every 2 min ·
year performance every 6 h."""
import logging, signal, sys, time
from common import db, kv_get, kv_set, load_env, setup_logging, record_error, BUDGETS
import pot, tracking, signals, yearperf, derivs, security

JOBS = [  # name, interval seconds, fn   (order matters: derivs feeds the ETH/USD quote price used by pot + tracking)
    ("derivs", 300, derivs.run),
    ("pot", 3600, pot.safe_run),
    ("tracking", 120, lambda c: (tracking.run(c), signals.run(c))),
    ("yearperf", 6 * 3600, yearperf.run),
]
stop = False


def _stop(*_):
    global stop
    stop = True


def _usage():
    u = {k: b.used for k, b in BUDGETS.items()}
    u["goplus"] = security.BUDGET.used
    return u


def _account(conn, delta):
    """Durable per-UTC-day request counts per source (kv budget_day:<date>), for the budget check in REPORT.md."""
    k = "budget_day:" + time.strftime("%Y-%m-%d", time.gmtime())
    day = kv_get(conn, k, {}) or {}
    for s, n in delta.items():
        day[s] = day.get(s, 0) + n
    kv_set(conn, k, day, "scheduler")


def main():
    load_env()
    setup_logging()
    log = logging.getLogger("run")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    conn = db()
    log.info("collector starting")
    while not stop:
        for name, every, fn in JOBS:
            if stop:
                break
            last = kv_get(conn, f"job:{name}:last", 0)   # durable: a restart doesn't re-run fresh jobs
            if time.time() - last < every:
                continue
            t0 = time.time()
            before = _usage()
            try:
                fn(conn)
            except Exception as e:
                record_error(conn, name, "job", repr(e))
            kv_set(conn, f"job:{name}:last", t0, "scheduler")
            delta = {k: v - before.get(k, 0) for k, v in _usage().items() if v - before.get(k, 0)}
            log.info("%s done in %.1fs; requests %s", name, time.time() - t0, delta)
            _account(conn, delta)
        for _ in range(10):
            if stop:
                break
            time.sleep(1)
    log.info("collector stopped")


if __name__ == "__main__":
    main()
