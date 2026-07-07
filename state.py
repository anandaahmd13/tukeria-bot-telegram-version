"""
Shared runtime state between the Telegram control thread and the stock watcher.

Everything the user can change from Telegram lives here behind a single lock.
The watcher reads a snapshot each loop; Telegram handlers mutate under the lock.
"""

import threading

import config


class State:
    def __init__(self):
        self._lock = threading.RLock()

        # --- user-configurable (via Telegram) -------------------
        self.watch = list(config.WATCH)          # slugs, priority order
        self.buy_qty = config.BUY_QTY
        self.max_buys = config.MAX_BUYS
        self.auto_buy = config.AUTO_BUY
        self.buy_once = config.BUY_ONCE
        self.poll_interval = config.POLL_INTERVAL
        self.target_key = None                    # chosen key dict, or None = new key

        # --- watcher control ------------------------------------
        self.running = False                      # is the watch loop active?
        self._stop = threading.Event()            # set -> watcher should exit its loop

        # --- last observed data (for /status, /stok) ------------
        self.last_stock = {}                      # slug -> True/False/None
        self.last_check = None                    # "HH:MM:SS"
        self.buys_done = 0
        self.bought = {}                          # slug -> orders placed this session
        self.logged_in = None                     # bool once known

    # ── context-manager access to the lock ─────────────────────
    def __enter__(self):
        self._lock.acquire()
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False

    # ── watcher lifecycle ───────────────────────────────────────
    def request_stop(self):
        self._stop.set()

    def clear_stop(self):
        self._stop.clear()

    def should_stop(self):
        return self._stop.is_set()

    # ── snapshots (read a consistent copy without holding lock long) ──
    def snapshot(self):
        with self._lock:
            return {
                "watch": list(self.watch),
                "buy_qty": self.buy_qty,
                "max_buys": self.max_buys,
                "auto_buy": self.auto_buy,
                "buy_once": self.buy_once,
                "poll_interval": self.poll_interval,
                "target_key": self.target_key,
                "running": self.running,
                "last_stock": dict(self.last_stock),
                "last_check": self.last_check,
                "buys_done": self.buys_done,
                "bought": dict(self.bought),
                "logged_in": self.logged_in,
            }
