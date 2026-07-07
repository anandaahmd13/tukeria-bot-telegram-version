"""
Owned API keys — list your keys, check live status, and show remaining time.

Two data sources on tukeria.com:
  • The /key page ("API Key kamu") embeds your purchased keys:
    id, key (full sk-…), productName, expiresAt.
  • POST /api/key-status {"apiKey": "..."} returns live status for one key:
    expiresAt, creditsBalance, enabled, expired, effectiveRpm, rate5h*, …

Run standalone to just see your keys + remaining time:
    python keys.py
"""

import json
import re
from datetime import datetime, timezone

import requests

import config
import tukeria_client as tk


# ── Time helpers ──────────────────────────────────────────────

def _parse_iso(ts):
    """Parse an ISO-8601 timestamp; tolerate a trailing Z and >6 fractional digits."""
    if not ts:
        return None
    ts = ts.replace("Z", "+00:00")
    # Python's fromisoformat wants 3 or 6 fractional digits — trim nanoseconds.
    m = re.match(r"^(.*\.\d{6})\d+(\+\d\d:\d\d)?$", ts)
    if m:
        ts = m.group(1) + (m.group(2) or "")
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def format_remaining(expires_at, now=None):
    """
    Humanize the time left until `expires_at`.
    Returns e.g. "1 hari 4 jam", "5 jam 12 mnt", "KEDALUWARSA", or
    "tanpa kedaluwarsa" when there's no expiry.
    """
    if not expires_at:
        return "tanpa kedaluwarsa"
    dt = _parse_iso(expires_at)
    if dt is None:
        return "?"
    now = now or datetime.now(timezone.utc)
    secs = int((dt - now).total_seconds())
    if secs <= 0:
        return "KEDALUWARSA"
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    parts = []
    if days:
        parts.append(f"{days} hari")
    if hours:
        parts.append(f"{hours} jam")
    if mins and not days:  # keep it to two units; drop minutes once we're in the days range
        parts.append(f"{mins} mnt")
    return " ".join(parts) or "<1 mnt"


def local_expiry(expires_at):
    """Format the absolute expiry in Asia/Jakarta-ish local text (best effort, UTC+7)."""
    dt = _parse_iso(expires_at)
    if dt is None:
        return "—"
    # tukeria shows times in Asia/Jakarta (UTC+7); shift without pulling in zoneinfo.
    from datetime import timedelta
    wib = dt.astimezone(timezone(timedelta(hours=7)))
    return wib.strftime("%Y-%m-%d %H:%M WIB")


def mask_key(k):
    """sk-1234abcd…wxyz — never print a full key to the console."""
    if not k:
        return ""
    return (k[:8] + "…" + k[-4:]) if len(k) > 14 else k


# ── Data fetch ────────────────────────────────────────────────

def list_owned_keys(session):
    """
    Read the "API Key kamu" section off the /key page.
    Returns [{'id','key','productName','expiresAt'}], de-duplicated by id.
    """
    html = session.get(config.BASE_URL + "/key", timeout=20).text
    blob = html.replace('\\"', '"')  # keys live inside escaped Next.js flight data
    out, seen = [], set()
    for m in re.finditer(r'\{"id":"[a-z0-9]{20,}","key":"sk-[^{}]*?\}', blob):
        try:
            d = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        kid = d.get("id")
        if not kid or kid in seen:
            continue
        seen.add(kid)
        out.append({
            "id": kid,
            "key": d.get("key"),
            "productName": d.get("productName"),
            "expiresAt": d.get("expiresAt"),
        })
    return out


def key_status(session, api_key):
    """Live status for one key via POST /api/key-status. Returns dict, or None on failure."""
    try:
        r = session.post(
            config.BASE_URL + "/api/key-status",
            data=json.dumps({"apiKey": api_key}),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": config.BASE_URL,
                "Referer": config.BASE_URL + "/key",
            },
            timeout=20,
        )
        if r.ok:
            return r.json()
    except (requests.RequestException, ValueError):
        pass
    return None


def enrich(session, keys):
    """Attach a 'status' dict (live) to each owned key when available."""
    for k in keys:
        k["status"] = key_status(session, k["key"])
    return keys


# ── Selection ─────────────────────────────────────────────────

def resolve_target_key(owned, selector):
    """
    Pick one owned key from `owned` using `selector`:
      None / "" / "new"  -> None  (buy a brand-new key)
      1, 2, 3… / "2"     -> the Nth key as shown in the startup list (1-based)
      "sk-496e"          -> match by key prefix
      "<id>"             -> exact key id
      "20M" / "100m"     -> case-insensitive substring of productName
    Returns the matched key dict, or None (meaning: new key).
    """
    if selector in (None, "", "new", "New", "NEW"):
        return None
    s = str(selector).strip()
    if s.isdigit():
        i = int(s) - 1
        return owned[i] if 0 <= i < len(owned) else None
    low = s.lower()
    for k in owned:
        if (k.get("key", "").lower().startswith(low)
                or (k.get("id") or "").lower() == low
                or low in (k.get("productName") or "").lower()):
            return k
    return None


# ── Pretty printing ───────────────────────────────────────────

def describe(k):
    """One-line summary for a key: product, remaining time, credits (if known)."""
    name = k.get("productName") or "Key"
    remain = format_remaining(k.get("expiresAt"))
    exp = local_expiry(k.get("expiresAt"))
    line = f"{name} [{mask_key(k.get('key'))}] — sisa {remain} (berakhir {exp})"
    st = k.get("status")
    if isinstance(st, dict):
        bits = []
        if st.get("creditsBalance") is not None:
            bits.append(f"kredit {st['creditsBalance']}")
        if st.get("expired"):
            bits.append("KEDALUWARSA")
        elif st.get("enabled") is False:
            bits.append("nonaktif")
        if bits:
            line += "  •  " + ", ".join(bits)
    return line


def print_owned(session, live=True):
    """Fetch and print all owned keys with their remaining time. Returns the key list."""
    keys = list_owned_keys(session)
    if not keys:
        print("  (belum ada API Key di akun ini)")
        return keys
    if live:
        enrich(session, keys)
    print(f"  API Key kamu ({len(keys)}):")
    for i, k in enumerate(keys, 1):
        print(f"    {i}. {describe(k)}")
    return keys


def main():
    s = tk.build_session()
    if not tk.check_logged_in(s):
        print("⚠️  Session cookie invalid/expired — update cookies.json.")
    print("=" * 60)
    print_owned(s, live=True)
    print("=" * 60)


if __name__ == "__main__":
    main()
