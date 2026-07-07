# Tukeria Auto-Buy — Telegram edition

Versi ini dikendalikan **penuh dari Telegram**. Tidak ada wizard terminal —
kamu pilih paket, jumlah, mode, dan target top-up key lewat tombol di chat,
lalu start/stop watcher kapan saja dari HP. Cocok dijalankan 24/7 di VPS.

## Isi folder

| File | Fungsi |
|------|--------|
| `bot.py` | Entry point. Jalankan ini. |
| `telegram_control.py` | Terima perintah & tombol dari Telegram (inbound). |
| `notify.py` | Kirim notif watcher ke Telegram (outbound). |
| `tg_api.py` | Wrapper Telegram Bot API (pakai `requests` saja). |
| `watcher.py` | Loop polling stok + checkout, bisa start/stop. |
| `state.py` | State runtime yang dibagi antar-thread (thread-safe). |
| `tukeria_client.py` | Session, cek stok, checkout ke tukeria.com. |
| `keys.py` | Daftar API key + sisa waktu (untuk pilih target top-up). |
| `config.py` | Default & konstanta; baca token dari `.env`. |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env          # lalu isi TG_TOKEN & TG_CHAT
```

Isi `.env`:
- `TG_TOKEN` — dari @BotFather.
- `TG_CHAT` — chat_id kamu (chat bot-mu sekali, cek di @userinfobot). Bot **hanya**
  menerima perintah dari chat_id ini.

Taruh `cookies.json` (cookie login tukeria.com) di folder ini — format sama
seperti versi lama: array `[{"name": "...", "value": "..."}, ...]`.

```bash
python bot.py
```

Buka Telegram, chat bot-mu, tap **/start**.

## Cara pakai dari Telegram

Menu utama muncul saat `/start`:

- **📦 Paket** — toggle tier yang dipantau (urutan tap = prioritas beli).
- **🔢 Qty** — order per paket (BUY_QTY).
- **⚙️ Mode** — Auto-buy / Auto-buy lalu stop / Alert saja.
- **🔑 Top-up key** — pilih key yang mau di-top-up, atau beli key baru.
- **📊 Cek stok** — cek stok sekarang juga.
- **▶️ Jalankan** — start watcher. **⏹️ Stop** — hentikan.

Perintah teks: `/start` `/status` `/stok` `/keys` `/go` `/stop` `/help`.

Saat restock, watcher checkout otomatis (kalau mode auto) dan mengirim **link
pembayaran QRIS** ke chat. Pembayaran tetap manual — tukeria juga meminta kamu
memilih "top up key yang ada" di halaman bayar, dan bot menunjukkan key mana.

> ⚠️ Bot membuat order uang asli pakai akunmu. Auto-buy saat restock bisa
> melanggar ToS tukeria dan berisiko akun diblokir. Itu keputusanmu.

## Jalan 24/7 di VPS

Bot ini idle-friendly (long-poll), jadi ringan. Di VPS Linux:

```bash
git clone <repo>            # atau scp folder ini ke VPS
cd tukeria-telegram
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # isi token
# upload cookies.json ke folder ini
```

Jalankan sebagai service systemd supaya auto-restart & nyala saat reboot.
Buat `/etc/systemd/system/tukeria.service`:

```ini
[Unit]
Description=Tukeria Auto-Buy (Telegram)
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=/home/USER/tukeria-telegram
ExecStart=/home/USER/tukeria-telegram/.venv/bin/python bot.py
Restart=always
RestartSec=5
# muat .env sebagai environment (opsional; config.py juga baca .env langsung)
EnvironmentFile=/home/USER/tukeria-telegram/.env

[Install]
WantedBy=multi-user.target
```

Ganti `USER` dan path sesuai punyamu, lalu:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tukeria
sudo systemctl status tukeria      # cek jalan
journalctl -u tukeria -f           # lihat log realtime
```

Cara ringan tanpa systemd: `tmux new -s tukeria` lalu `python bot.py`,
detach dengan `Ctrl+B D`. Tapi systemd lebih andal (auto-restart kalau crash).

## Catatan keamanan

- `.env` dan `cookies.json` sudah masuk `.gitignore` — jangan commit keduanya.
- Kalau token pernah ter-commit / bocor, regenerate lewat @BotFather.
- Cookie tukeria bisa kedaluwarsa; kalau `/status` bilang cookie invalid,
  perbarui `cookies.json` dan restart bot.
