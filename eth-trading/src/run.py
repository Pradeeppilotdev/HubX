"""Single scheduler process: one rate budget per source across all collectors.
discovery hourly · tracking (swaps+LP) every 2 min · derivatives every 5 min · year performance every 6 h."""
import logging, signal, sys, time
from common import db, kv_get, kv_set, load_env, setup_logging, record_error
import discovery, tracking, yearperf, derivs

JOBS = [  # name, interval seconds, fn
    ("discovery", 3600, discovery.safe_run),
    ("derivs", 300, derivs.run),
    ("tracking", 120, tracking.run),
    ("yearperf", 6 * 3600, yearperf.run),
]
stop = False


def _stop(*_):
    global stop
    stop = True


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
            try:
                fn(conn)
            except Exception as e:
                record_error(conn, name, "job", repr(e))
            kv_set(conn, f"job:{name}:last", t0, "scheduler")
            log.info("%s done in %.1fs", name, time.time() - t0)
        for _ in range(10):
            if stop:
                break
            time.sleep(1)
    log.info("collector stopped")


if __name__ == "__main__":
    main()
