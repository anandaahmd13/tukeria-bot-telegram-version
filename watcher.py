"""
Stock watcher — the polling loop that used to live in bot.py's main().

Runs on its own thread. It reads a fresh snapshot of the shared State each
iteration, so changes made from Telegram (packages, qty, mode) take effect on
the next poll. Notifications go out through the `notify` module (Telegram).

The loop exits when state.should_stop() is set (via /stop) or the watch list
is exhausted by BUY_ONCE / MAX_BUYS.
"""

import time

import config
import tukeria_client as tk
import notify


def run_watch(session, state):
    """
    Blocking watch loop. Call this on a dedicated thread.
    Sets state.running True for its lifetime and False on exit.
    """
    with state:
        state.running = True
        state.clear_stop()
        state.buys_done = 0
        state.bought = {}

    notify.watch_started(state)

    prev = {}  # slug -> last known in-stock bool

    try:
        while True:
            if state.should_stop():
                break

            snap = state.snapshot()
            watch = snap["watch"]

            try:
                status = tk.get_stock(session, watch)
            except Exception as e:
                notify.watch_error(f"Stock check error: {e}")
                # honor stop even while sleeping
                if _sleep_or_stop(state, snap["poll_interval"]):
                    break
                continue

            stamp = time.strftime("%H:%M:%S")
            with state:
                state.last_stock = status
                state.last_check = stamp

            # Act on restock transitions, in priority order.
            done = False
            for slug in watch:
                avail = status.get(slug)
                was = prev.get(slug)
                restocked = (avail is True and was is not True)

                snap = state.snapshot()  # re-read: qty/mode may have changed
                if restocked and snap["bought"].get(slug, 0) < snap["buy_qty"]:
                    notify.restock(slug)

                    if not snap["auto_buy"]:
                        prev[slug] = avail
                        continue

                    if _buy_loop(session, state, slug):
                        done = True  # BUY_ONCE triggered
                        break

                prev[slug] = avail

            if done:
                break

            if _sleep_or_stop(state, state.snapshot()["poll_interval"]):
                break
    finally:
        with state:
            state.running = False
        notify.watch_stopped(state)


def _buy_loop(session, state, slug):
    """
    Buy up to BUY_QTY units of `slug`, back to back.
    Returns True if BUY_ONCE fired (caller should stop the whole watch).
    """
    while True:
        snap = state.snapshot()
        if snap["bought"].get(slug, 0) >= snap["buy_qty"]:
            return False
        if snap["buys_done"] >= snap["max_buys"]:
            notify.watch_error(f"MAX_BUYS ({snap['max_buys']}) tercapai — berhenti beli.")
            return False

        ok, payload = tk.checkout(session, slug)
        if ok:
            with state:
                state.buys_done += 1
                state.bought[slug] = state.bought.get(slug, 0) + 1
                n = state.bought[slug]
                qty = state.buy_qty
                target = state.target_key
                once = state.buy_once
            notify.bought(slug, payload["payment_url"], n, qty, target)
            if once:
                return True
        else:
            # out_of_stock => someone beat us to it; stop hammering, wait for next restock.
            notify.buy_failed(slug, payload)
            return False


def _sleep_or_stop(state, seconds):
    """Sleep in small slices so /stop is responsive. Returns True if stop requested."""
    end = seconds
    step = 0.5
    waited = 0.0
    while waited < end:
        if state.should_stop():
            return True
        time.sleep(min(step, end - waited))
        waited += step
    return state.should_stop()
