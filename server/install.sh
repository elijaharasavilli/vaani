#!/usr/bin/env bash
# Puts the clinic app on an Ubuntu 24.04 server. Safe to run again.
#   sudo bash clinturn/server/install.sh                 a free test address is made from the server's number
#   sudo bash clinturn/server/install.sh clinturn.com    with your own address
set -euo pipefail
[ "$(id -u)" = 0 ] || exec sudo bash "$0" "$@"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/clinturn DATA=/var/lib/clinturn ENV=/etc/clinturn.env
step() { printf '\n== %s\n' "$1"; }

step "1 of 6: programs"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-venv caddy curl >/dev/null
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "This server is too old. Use Ubuntu 24.04."; exit 1; }
if [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -lt 1800 ] && [ -z "$(swapon --noheadings 2>/dev/null)" ] && [ ! -e /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab || rm -f /swapfile
fi

step "2 of 6: the app"
id clinturn >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin clinturn
install -d -m 755 "$APP" "$APP/releases"
install -d -m 700 -o clinturn -g clinturn "$DATA"
install -m 755 "$HERE/server/clinturn" /usr/local/bin/clinturn
NEW="$(/usr/local/bin/clinturn _unpack "$HERE")"

step "3 of 6: settings"
if [ ! -e "$ENV" ]; then
  ADDRESS="${1:-}"
  if [ -z "$ADDRESS" ]; then
    IP="$(curl -4 -fsS --max-time 15 https://api.ipify.org || curl -4 -fsS --max-time 15 https://ifconfig.me || true)"
    [[ "$IP" =~ ^[0-9.]+$ ]] || { echo "I could not find the number of this server. Run it again with the Public IP from the Oracle page, dots as lines: sudo bash $0 140-238-1-2.sslip.io"; exit 1; }
    ADDRESS="${IP//./-}.sslip.io"
  fi
  PHONE="$(head -n 1 "$HERE/phone.txt" 2>/dev/null | tr -d '\r"\\$`' || true)"
  umask 077
  cat > "$ENV" <<X
APP_DATA=$DATA
APP_PUBLIC_URL=https://$ADDRESS
APP_MESSAGE_MODE=test
APP_PHONE="$PHONE"
APP_CALL_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
X
  umask 022
  echo "$ADDRESS" > "$APP/addresses"
elif [ -n "${1:-}" ]; then
  /usr/local/bin/clinturn _address "$1"
fi

step "4 of 6: starts by itself, backup every night, look every 5 minutes"
cp "$HERE"/server/units/* /etc/systemd/system/
systemctl daemon-reload
/usr/local/bin/clinturn _switch "$NEW"
systemctl enable --quiet clinturn clinturn-night.timer clinturn-check.timer
systemctl start clinturn-night.timer clinturn-check.timer

step "5 of 6: https"
/usr/local/bin/clinturn _web
if iptables -S INPUT 2>/dev/null | grep -q 'REJECT\|DROP'; then      # Oracle's Ubuntu closes everything except ssh
  for p in 443 80; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport $p -j ACCEPT; done
  command -v netfilter-persistent >/dev/null && netfilter-persistent save >/dev/null 2>&1 || true
fi

step "6 of 6: your own login"
PASS=""
if [ ! -e "$APP/admin-made" ]; then PASS="$(/usr/local/bin/clinturn _password elijah)"; touch "$APP/admin-made"; fi
URL="$(sed -n 's/^APP_PUBLIC_URL=//p' "$ENV")"
OUT=no; for _ in 1 2 3 4 5 6; do curl -fsS --max-time 8 "$URL/healthz" >/dev/null 2>&1 && OUT=yes && break; sleep 5; done
echo; echo "------------------------------------------------------------"
echo "The app runs."
echo "Address:      $URL"
echo "Your page:    $URL/admin"
[ -n "$PASS" ] && echo "Username:     elijah" && echo "Password:     $PASS      (write it down, it is shown only now)"
[ "$OUT" = yes ] || echo "NOT OPEN FROM OUTSIDE YET: in the Oracle page open the ports 80 and 443, see server/README.md step 3. Then open the address."
echo "Next:         sudo clinturn telegram     (backup every night to your Telegram)"
echo "------------------------------------------------------------"
