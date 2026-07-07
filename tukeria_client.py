"""
Tukeria API client — session, stock check, and checkout.
Everything talks to tukeria.com through your logged-in cookies.
"""

import json
import re

import requests

import config


def build_session():
    """Load cookies.json and return an authenticated requests.Session."""
    with open(config.COOKIES_FILE, "r", encoding="utf-8") as f:
        cookies = {c["name"]: c["value"] for c in json.load(f)}

    s = requests.Session()
    s.headers.update({
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/126.0.0.0 Safari/537.36"),
        "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
    })
    for name, value in cookies.items():
        s.cookies.set(name, value, domain="tukeria.com")
    return s


def check_logged_in(session):
    """Quick sanity check that the session cookie is still valid."""
    try:
        html = session.get(config.BASE_URL + "/", timeout=20).text
        # Logged-in pages show "Keluar"/"Saldo"; logged-out show only "Masuk"/"Daftar".
        return ("Keluar" in html) or ("Saldo" in html) or ("saldo" in html)
    except Exception:
        return False


def get_stock(session, slugs=None):
    """
    Fetch the homepage and return {slug: True/False/None}.
    True = in stock, False = sold out, None = product not found on page.

    `slugs` defaults to config.WATCH; pass an explicit list to check a
    runtime-chosen set (this edition picks packages from Telegram).

    Reads the embedded  "productSlug":"...","...","soldOut":true|false  flag,
    which is the site's own source of truth (more reliable than button text).
    """
    if slugs is None:
        slugs = config.WATCH
    html = session.get(config.BASE_URL + "/", timeout=20).text
    status = {}
    for slug in slugs:
        # Find this product's block and read its soldOut flag.
        m = re.search(
            r'productSlug\\?"\s*:\s*\\?"' + re.escape(slug)
            + r'\\?".*?soldOut\\?"\s*:\s*(true|false)',
            html, re.S)
        if not m:
            status[slug] = None
        else:
            status[slug] = (m.group(1) == "false")  # soldOut:false => in stock
    return status


def checkout(session, slug):
    """
    Attempt to buy one unit of `slug`.

    Returns (ok, payload):
      ok=True  -> payload = {"orderRef": "...", "payment_url": ".../checkout/REF"}
      ok=False -> payload = {"code": "...", "message": "...", "http": <status>}
    """
    try:
        r = session.post(
            config.BASE_URL + "/api/checkout",
            data=json.dumps({"productSlug": slug}),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": config.BASE_URL,
                "Referer": config.BASE_URL + "/",
            },
            timeout=20,
        )
    except Exception as e:
        return False, {"code": "network_error", "message": str(e), "http": 0}

    # Parse JSON if we can
    try:
        data = r.json()
    except Exception:
        data = {}

    if r.ok and isinstance(data, dict) and data.get("orderRef"):
        ref = data["orderRef"]
        return True, {
            "orderRef": ref,
            "payment_url": f"{config.BASE_URL}/checkout/{ref}",
        }

    # Error shape observed from the API: {"error":{"code":..,"message":..}}
    err = data.get("error", {}) if isinstance(data, dict) else {}
    return False, {
        "code": err.get("code", "unknown"),
        "message": err.get("message", r.text[:200]),
        "http": r.status_code,
    }
