#!/usr/bin/env bash
# İndirim Botu kurulumu (Ubuntu / Debian VPS). Kullanım:  sudo bash install.sh
set -e
DIR=/opt/indirim-bot
REPO="${REPO:-https://github.com/bykulaner-ux/indirim-bot.git}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"

echo "==> Paketler kuruluyor"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git >/dev/null

echo "==> Dosyalar $DIR klasörüne"
if [ -n "$SRC" ] && [ -f "$SRC/bot.py" ]; then
  mkdir -p "$DIR"
  cp -n "$SRC/config.yaml" "$DIR/" 2>/dev/null || true
  cp "$SRC"/*.py "$SRC/requirements.txt" "$SRC/install.sh" "$DIR/"
elif [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull -q --ff-only
else
  git clone -q "$REPO" "$DIR"
fi
cd "$DIR"

echo "==> Python ortamı"
python3 -m venv venv
./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt

if ! grep -q '^TELEGRAM_TOKEN=[0-9]' .env 2>/dev/null; then
  echo
  echo "BotFather'ın verdiği Telegram token'ını yapıştır ve Enter'a bas:"
  read -r TOKEN < /dev/tty
  echo "TELEGRAM_TOKEN=$TOKEN" > .env
  chmod 600 .env
fi

echo "==> Sistem servisi (7/24, çökerse kendini yeniden başlatır)"
cat > /etc/systemd/system/indirim-bot.service <<EOF
[Unit]
Description=Indirim Botu
After=network-online.target
[Service]
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/python $DIR/bot.py
Restart=always
RestartSec=20
Environment=TZ=Europe/Istanbul
EnvironmentFile=$DIR/.env
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q indirim-bot

echo "==> Kaynak testi"
./venv/bin/python bot.py test || true

systemctl restart indirim-bot
echo
echo "✅ Kuruldu. Şimdi Telegram'da kendi botuna /start yaz."
echo "   Log:      journalctl -u indirim-bot -f"
echo "   Ayarlar:  nano $DIR/config.yaml  (sonra: systemctl restart indirim-bot)"
