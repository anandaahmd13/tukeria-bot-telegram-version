"""
Tukeria Auto-Buy (Telegram edition) — configuration.

Secrets (TG_TOKEN, TG_CHAT) are read from a .env file so they never end up in
git. Everything else you can tweak right here — but with this edition you'll
usually pick packages / quantities / mode from Telegram at runtime instead.
"""

import os


# ── .env loader (no external dependency) ──────────────────────
def _load_dotenv(path=".env"):
    """Minimal KEY=VALUE parser. Real environment variables win over the file."""
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip('"').strip("'")
            # Don't clobber a value already set in the real environment.
            os.environ.setdefault(key, val)


_load_dotenv()


# ── Telegram (from .env) ──────────────────────────────────────
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT  = os.environ.get("TG_CHAT", "").strip()   # owner chat_id — only this user may command the bot


# ── Default behaviour (Telegram menu can override at runtime) ──
# Watch these tiers, in PRIORITY order (first available gets bought first).
WATCH = [
    "kiro-20m-200rpm-1d",
]

AUTO_BUY      = True    # True: call /api/checkout on restock. False: alert only.
POLL_INTERVAL = 8       # seconds between stock checks (don't go too low / rate-limit)
BUY_ONCE      = False   # stop after the first successful order (avoid double-buying)
BUY_QTY       = 2       # orders per product (each order = separate QRIS payment link)
MAX_BUYS      = 4       # hard cap on total orders per watch session, as a safety net

# Which of YOUR keys to top up. None -> buy a brand-new key. See keys.resolve_target_key.
TARGET_KEY = None

SHOW_KEYS  = True

# ── Files ─────────────────────────────────────────────────────
COOKIES_FILE = "cookies.json"

# ── Constants (rarely change) ─────────────────────────────────
BASE_URL = "https://tukeria.com"
LABELS = {
    "kiro-20m-200rpm-1d":  "Kiro 20M Tokens  (Rp15.000)",
    "kiro-50m-200rpm-1d":  "Kiro 50M Tokens  (Rp25.000)",
    "kiro-100m-200rpm-1d": "Kiro 100M Tokens (Rp50.000)",
    "kiro-200m-200rpm-1d": "Kiro 200M Tokens (Rp100.000)",
}
