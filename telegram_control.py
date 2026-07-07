"""
Telegram control — the inbound side (you -> bot).

Runs a long-poll loop on its own thread. It authenticates every update against
the owner chat_id (config.TG_CHAT), then dispatches commands and inline-button
taps to mutate the shared State and start/stop the watcher thread.

Commands:
  /start   show the main menu
  /status  current settings + last stock snapshot
  /stok    force a live stock check now
  /keys    list your owned keys (to pick a top-up target)
  /go      start the watcher with current settings
  /stop    stop the watcher
  /help    command list

Buttons walk you through: pick packages -> qty -> mode -> (optional) top-up key.
"""

import threading

import config
import tg_api
import keys as keymod
import tukeria_client as tk
import watcher


class Controller:
    def __init__(self, session, state):
        self.session = session
        self.state = state
        self.offset = None
        self._watch_thread = None
        self._owned_cache = []   # last fetched owned keys (for numbered top-up choice)

    # ── main loop ───────────────────────────────────────────────
    def run(self):
        """Blocking long-poll loop. Call on a dedicated thread."""
        # Greet on startup so you know the bot is alive.
        tg_api.send_message(
            config.TG_CHAT,
            "🤖 <b>Tukeria bot aktif.</b>\nKetik /start untuk mengatur & menjalankan.",
            reply_markup=self._main_menu_kb(),
        )
        while True:
            updates = tg_api.get_updates(self.offset, timeout=30)
            for upd in updates:
                self.offset = upd["update_id"] + 1
                try:
                    self._dispatch(upd)
                except Exception as e:
                    tg_api.send_message(config.TG_CHAT, f"⚠️ Error handling update: {e}")

    # ── auth ────────────────────────────────────────────────────
    def _authorized(self, chat_id):
        return str(chat_id) == str(config.TG_CHAT)

    # ── dispatch ────────────────────────────────────────────────
    def _dispatch(self, upd):
        if "message" in upd:
            msg = upd["message"]
            chat_id = msg.get("chat", {}).get("id")
            if not self._authorized(chat_id):
                tg_api.send_message(chat_id, "⛔ Kamu tidak diizinkan mengendalikan bot ini.")
                return
            text = (msg.get("text") or "").strip()
            self._handle_command(text)
        elif "callback_query" in upd:
            cq = upd["callback_query"]
            chat_id = cq.get("message", {}).get("chat", {}).get("id")
            if not self._authorized(chat_id):
                tg_api.answer_callback_query(cq["id"], "⛔ Tidak diizinkan.")
                return
            self._handle_callback(cq)

    # ── text commands ───────────────────────────────────────────
    def _handle_command(self, text):
        cmd = text.split()[0].lower() if text else ""
        if cmd in ("/start", "/menu"):
            tg_api.send_message(config.TG_CHAT, self._status_text(),
                                reply_markup=self._main_menu_kb())
        elif cmd == "/status":
            tg_api.send_message(config.TG_CHAT, self._status_text(),
                                reply_markup=self._main_menu_kb())
        elif cmd == "/stok":
            self._cmd_stok()
        elif cmd == "/keys":
            self._cmd_keys()
        elif cmd == "/go":
            self._start_watcher()
        elif cmd == "/stop":
            self._stop_watcher()
        elif cmd == "/help":
            tg_api.send_message(config.TG_CHAT, self._help_text())
        else:
            tg_api.send_message(config.TG_CHAT,
                                "Perintah tidak dikenal. Ketik /help.",
                                reply_markup=self._main_menu_kb())

    # ── button taps ─────────────────────────────────────────────
    def _handle_callback(self, cq):
        data = cq.get("data", "")
        msg = cq.get("message", {})
        message_id = msg.get("id") or msg.get("message_id")
        tg_api.answer_callback_query(cq["id"])

        if data == "menu":
            tg_api.edit_message_text(config.TG_CHAT, message_id, self._status_text(),
                                     reply_markup=self._main_menu_kb())
        elif data == "pkg":
            tg_api.edit_message_text(config.TG_CHAT, message_id,
                                     "📦 Pilih paket yang dipantau (tap untuk toggle):",
                                     reply_markup=self._packages_kb())
        elif data.startswith("pkg:"):
            self._toggle_package(data.split(":", 1)[1], message_id)
        elif data == "qty":
            tg_api.edit_message_text(config.TG_CHAT, message_id,
                                     "🔢 Order per paket (BUY_QTY):",
                                     reply_markup=self._qty_kb())
        elif data.startswith("qty:"):
            self._set_qty(int(data.split(":", 1)[1]), message_id)
        elif data == "mode":
            tg_api.edit_message_text(config.TG_CHAT, message_id,
                                     "⚙️ Mode pembelian:",
                                     reply_markup=self._mode_kb())
        elif data.startswith("mode:"):
            self._set_mode(data.split(":", 1)[1], message_id)
        elif data == "keys":
            self._show_key_menu(message_id)
        elif data.startswith("key:"):
            self._set_target_key(data.split(":", 1)[1], message_id)
        elif data == "go":
            self._start_watcher()
        elif data == "stop":
            self._stop_watcher()
        elif data == "stok":
            self._cmd_stok()

    # ── package selection ───────────────────────────────────────
    def _toggle_package(self, slug, message_id):
        if slug not in config.LABELS:
            return
        with self.state:
            if slug in self.state.watch:
                self.state.watch.remove(slug)
            else:
                self.state.watch.append(slug)
        tg_api.edit_message_text(config.TG_CHAT, message_id,
                                 "📦 Pilih paket yang dipantau (tap untuk toggle):",
                                 reply_markup=self._packages_kb())

    def _packages_kb(self):
        snap = self.state.snapshot()
        rows = []
        for slug, label in config.LABELS.items():
            mark = "✅ " if slug in snap["watch"] else "▫️ "
            rows.append([tg_api.button(mark + label, f"pkg:{slug}")])
        rows.append([tg_api.button("⬅️ Menu", "menu")])
        return tg_api.keyboard(rows)

    # ── qty selection ───────────────────────────────────────────
    def _set_qty(self, qty, message_id):
        with self.state:
            self.state.buy_qty = qty
            # keep MAX_BUYS sane relative to qty * packages
            need = qty * max(1, len(self.state.watch))
            if self.state.max_buys < need:
                self.state.max_buys = need
        tg_api.edit_message_text(config.TG_CHAT, message_id,
                                 f"🔢 Order per paket di-set ke {qty}.",
                                 reply_markup=self._main_menu_kb())

    def _qty_kb(self):
        rows = [[tg_api.button(str(n), f"qty:{n}") for n in (1, 2, 3, 5)],
                [tg_api.button("10", "qty:10"), tg_api.button("20", "qty:20")],
                [tg_api.button("⬅️ Menu", "menu")]]
        return tg_api.keyboard(rows)

    # ── mode selection ──────────────────────────────────────────
    def _set_mode(self, mode, message_id):
        with self.state:
            if mode == "auto":
                self.state.auto_buy = True
                self.state.buy_once = False
            elif mode == "once":
                self.state.auto_buy = True
                self.state.buy_once = True
            elif mode == "alert":
                self.state.auto_buy = False
                self.state.buy_once = False
        tg_api.edit_message_text(config.TG_CHAT, message_id, self._status_text(),
                                 reply_markup=self._main_menu_kb())

    def _mode_kb(self):
        rows = [
            [tg_api.button("🛒 Auto-buy (semua qty)", "mode:auto")],
            [tg_api.button("1️⃣ Auto-buy lalu stop (BUY_ONCE)", "mode:once")],
            [tg_api.button("🔔 Alert saja (tanpa order)", "mode:alert")],
            [tg_api.button("⬅️ Menu", "menu")],
        ]
        return tg_api.keyboard(rows)

    # ── top-up key selection ────────────────────────────────────
    def _show_key_menu(self, message_id):
        tg_api.edit_message_text(config.TG_CHAT, message_id, "⏳ Mengambil daftar key...")
        owned = keymod.list_owned_keys(self.session)
        keymod.enrich(self.session, owned)
        self._owned_cache = owned
        rows = [[tg_api.button("🆕 Beli key BARU (jangan top up)", "key:new")]]
        for i, k in enumerate(owned):
            name = k.get("productName") or "Key"
            remain = keymod.format_remaining(k.get("expiresAt"))
            rows.append([tg_api.button(f"{name} — sisa {remain}", f"key:{i}")])
        rows.append([tg_api.button("⬅️ Menu", "menu")])
        head = "🔑 Pilih target top-up:" if owned else "🔑 Tidak ada key — akan beli key baru."
        tg_api.edit_message_text(config.TG_CHAT, message_id, head,
                                 reply_markup=tg_api.keyboard(rows))

    def _set_target_key(self, sel, message_id):
        with self.state:
            if sel == "new":
                self.state.target_key = None
                label = "(beli key BARU)"
            else:
                i = int(sel)
                if 0 <= i < len(self._owned_cache):
                    self.state.target_key = self._owned_cache[i]
                    k = self._owned_cache[i]
                    label = f"{k.get('productName')} [{keymod.mask_key(k.get('key'))}]"
                else:
                    label = "(pilihan tidak valid)"
        tg_api.edit_message_text(config.TG_CHAT, message_id,
                                 f"🔑 Target top-up: {label}",
                                 reply_markup=self._main_menu_kb())

    # ── watcher lifecycle ───────────────────────────────────────
    def _start_watcher(self):
        snap = self.state.snapshot()
        if snap["running"]:
            tg_api.send_message(config.TG_CHAT, "⚠️ Watcher sudah jalan. /stop dulu untuk mengubah.")
            return
        if not snap["watch"]:
            tg_api.send_message(config.TG_CHAT, "⚠️ Belum ada paket dipilih. Buka menu 📦 Paket.")
            return
        self._watch_thread = threading.Thread(
            target=watcher.run_watch, args=(self.session, self.state), daemon=True)
        self._watch_thread.start()

    def _stop_watcher(self):
        snap = self.state.snapshot()
        if not snap["running"]:
            tg_api.send_message(config.TG_CHAT, "ℹ️ Watcher memang sedang tidak jalan.")
            return
        self.state.request_stop()
        tg_api.send_message(config.TG_CHAT, "⏹️ Menghentikan watcher...")

    # ── on-demand stock check ───────────────────────────────────
    def _cmd_stok(self):
        snap = self.state.snapshot()
        watch = snap["watch"] or list(config.LABELS.keys())
        try:
            status = tk.get_stock(self.session, watch)
        except Exception as e:
            tg_api.send_message(config.TG_CHAT, f"⚠️ Gagal cek stok: {e}")
            return
        lines = []
        for slug in watch:
            avail = status.get(slug)
            mark = "🟢 IN STOCK" if avail else ("🔴 habis" if avail is False else "❔")
            lines.append(f"{mark}  {config.LABELS.get(slug, slug)}")
        tg_api.send_message(config.TG_CHAT, "📊 <b>Stok sekarang:</b>\n" + "\n".join(lines))

    def _cmd_keys(self):
        owned = keymod.list_owned_keys(self.session)
        keymod.enrich(self.session, owned)
        if not owned:
            tg_api.send_message(config.TG_CHAT, "🔑 Belum ada API Key di akun ini.")
            return
        lines = [f"{i+1}. {keymod.describe(k)}" for i, k in enumerate(owned)]
        tg_api.send_message(config.TG_CHAT, "🔑 <b>API Key kamu:</b>\n" + "\n".join(lines))

    # ── text builders ───────────────────────────────────────────
    def _status_text(self):
        snap = self.state.snapshot()
        watch = snap["watch"]
        pkgs = "\n".join(f"  • {config.LABELS.get(s, s)}" for s in watch) or "  (belum ada)"
        if snap["auto_buy"]:
            mode = "Auto-buy + stop (BUY_ONCE)" if snap["buy_once"] else "Auto-buy"
        else:
            mode = "Alert saja"
        target = snap["target_key"]
        tline = (f"{target.get('productName')} [{keymod.mask_key(target.get('key'))}]"
                 if target else "beli key BARU")
        run = "🟢 JALAN" if snap["running"] else "⚪ berhenti"
        stok = ""
        if snap["last_stock"]:
            bits = []
            for slug in watch:
                a = snap["last_stock"].get(slug)
                bits.append(("🟢" if a else ("🔴" if a is False else "❔")))
            stok = f"\nStok terakhir [{snap['last_check']}]: {' '.join(bits)}"
        login = ""
        if snap["logged_in"] is False:
            login = "\n⚠️ Cookie sesi tidak valid — perbarui cookies.json."
        return (
            f"<b>Status watcher: {run}</b>\n"
            f"Paket (prioritas):\n{pkgs}\n"
            f"Mode: {mode}\n"
            f"Order/paket: {snap['buy_qty']} (batas total {snap['max_buys']})\n"
            f"Poll tiap: {snap['poll_interval']}s\n"
            f"Target top-up: {tline}"
            f"{stok}{login}"
        )

    def _help_text(self):
        return (
            "<b>Perintah:</b>\n"
            "/start — menu utama\n"
            "/status — lihat pengaturan & stok terakhir\n"
            "/stok — cek stok sekarang\n"
            "/keys — daftar API key kamu\n"
            "/go — jalankan watcher\n"
            "/stop — hentikan watcher\n"
            "/help — bantuan ini"
        )

    # ── main menu keyboard ──────────────────────────────────────
    def _main_menu_kb(self):
        snap = self.state.snapshot()
        run_btn = (tg_api.button("⏹️ Stop", "stop") if snap["running"]
                   else tg_api.button("▶️ Jalankan (/go)", "go"))
        return tg_api.keyboard([
            [tg_api.button("📦 Paket", "pkg"), tg_api.button("🔢 Qty", "qty")],
            [tg_api.button("⚙️ Mode", "mode"), tg_api.button("🔑 Top-up key", "keys")],
            [tg_api.button("📊 Cek stok", "stok"), tg_api.button("🔄 Status", "menu")],
            [run_btn],
        ])
