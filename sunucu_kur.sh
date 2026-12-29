#!/usr/bin/env bash
# Yodea Lisans Sunucusu: tek komutla sunucu kurulumu (Ubuntu/Debian; Docker + Postgres + otomatik https)
# Kullanım (sunucuda, yodea_lisans klasörünün içinden):   sudo bash sunucu_kur.sh [alan.adiniz.com.tr]
set -euo pipefail

DRY="${DRY_RUN:-0}"          # DRY_RUN=1: hiçbir sistem komutu çalıştırmadan dosyaları üretir (deneme)
say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
hata() { printf '\n\033[31mHATA:\033[0m %s\n' "$*" >&2; exit 1; }
calistir() { if [ "$DRY" = 1 ]; then echo "  [deneme] $*"; else "$@"; fi; }

cd "$(dirname "$0")"
[ -f docker-compose.yml ] && [ -d app ] || hata "Bu betiği yodea_lisans klasörünün içinden çalıştırın."
if [ "$DRY" != 1 ]; then
  [ "$(id -u)" -eq 0 ] || hata "root olarak çalıştırın:  sudo bash sunucu_kur.sh"
  command -v apt-get >/dev/null 2>&1 || hata "Bu betik Ubuntu/Debian içindir."
fi

# ---- 1. Alan adı
ALAN="${1:-${ALAN_ADI:-}}"
[ -n "$ALAN" ] || read -r -p "Bu sunucunun alan adı (örn. lisans.firmaniz.com.tr): " ALAN
ALAN="$(echo "$ALAN" | tr 'A-Z' 'a-z' | sed 's#^https\{0,1\}://##; s#/.*$##')"
[[ "$ALAN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] || hata "Alan adı geçersiz: '$ALAN'"

SUNUCU_IP="$(curl -4 -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true)"
ALAN_IP="$(getent ahostsv4 "$ALAN" 2>/dev/null | awk '{print $1; exit}' || true)"
if [ -n "$SUNUCU_IP" ] && [ "$SUNUCU_IP" != "$ALAN_IP" ]; then
  echo "UYARI: $ALAN şu an '${ALAN_IP:-çözümlenemedi}' adresine bakıyor, bu sunucunun adresi '$SUNUCU_IP'."
  echo "       Alan adınızın DNS panelinde bir A kaydı ile $SUNUCU_IP adresine yönlendirilmesi gerekir; yoksa https sertifikası alınamaz."
  if [ "${OTOMATIK:-0}" != 1 ]; then
    read -r -p "Yine de devam edilsin mi? (e/H) " CEVAP
    [ "$CEVAP" = e ] || exit 1
  fi
fi

# ---- 2. Gizli bilgiler ve ayar dosyaları
if [ -f .env ] && [ "${YENIDEN:-0}" != 1 ]; then
  hata ".env zaten var (daha önce kurulmuş olabilir); veritabanı parolasını bozmamak için durdum. Güncellemek için: docker compose up -d --build"
fi
SECRET="$(openssl rand -hex 24)"
DB_PAROLA="$(openssl rand -hex 16)"
ADMIN_PAROLA="$(openssl rand -base64 18 | tr -d '/+=')"
cat > .env <<EOF
SECRET_KEY=$SECRET
ADMIN_USER=admin
ADMIN_PASSWORD=$ADMIN_PAROLA
DB_PASSWORD=$DB_PAROLA
PUBLIC_URL=https://$ALAN
ILETISIM=${ILETISIM:-info@yodea.com.tr}
UYARI_GUN=30
TAMAMLANMA_ORANI=0.9
OTOMATIK_GEC=mp4
PAKET_TOLERANS_SAAT=72
EOF
chmod 600 .env
cat > Caddyfile <<EOF
$ALAN {
    reverse_proxy app:8000
}
EOF

# ---- 3. Docker
if ! command -v docker >/dev/null 2>&1; then
  say "Docker kuruluyor…"
  calistir bash -c 'curl -fsSL https://get.docker.com | sh'
fi

# ---- 4. Güvenlik duvarı (yalnızca SSH, 80 ve 443 açık kalır)
if [ "${GUVENLIK_DUVARI:-sor}" != hayir ] && command -v ufw >/dev/null 2>&1; then
  SSH_PORT="$(sshd -T 2>/dev/null | awk '$1=="port"{print $2; exit}' || true)"; SSH_PORT="${SSH_PORT:-22}"
  CEVAP=e
  if [ "${OTOMATIK:-0}" != 1 ]; then read -r -p "Güvenlik duvarı açılsın mı (SSH:$SSH_PORT, 80, 443 dışı kapanır)? (E/h) " CEVAP; fi
  if [ "$CEVAP" != h ] && [ "$CEVAP" != H ]; then
    calistir ufw allow "$SSH_PORT"/tcp; calistir ufw allow 80/tcp; calistir ufw allow 443/tcp; calistir ufw --force enable
  fi
fi

# ---- 5. Uygulamayı başlat
say "Uygulama başlatılıyor (ilk seferde birkaç dakika sürebilir)…"
calistir docker compose up -d --build
HAZIR=0
if [ "$DRY" != 1 ]; then
  for _ in $(seq 1 60); do
    if docker compose exec -T app python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health',timeout=3).status==200 else 1)" >/dev/null 2>&1; then
      HAZIR=1; break
    fi
    sleep 2
  done
fi
# İlk admin oluştuktan sonra başlangıç parolası dosyada kalmasın
[ "$HAZIR" = 1 ] && sed -i '/^ADMIN_PASSWORD=/d' .env

# ---- 6. Günlük yedek (her gece 03:00, 14 gün saklanır)
YEDEK=/root/yedekler
if [ "$DRY" = 1 ]; then
  echo "  [deneme] /etc/cron.d/yodea-lisans-yedek yazılırdı"
else
  mkdir -p "$YEDEK"
  cat > /etc/cron.d/yodea-lisans-yedek <<EOC
0 3 * * * root cd $PWD && docker compose exec -T db pg_dump -U lisans lisans | gzip > $YEDEK/lisans-\$(date +\\%F).sql.gz && find $YEDEK -name 'lisans-*.sql.gz' -mtime +14 -delete
EOC
fi

say "Kurulum tamamlandı"
echo "Panel adresi : https://$ALAN/panel"
if [ "$HAZIR" = 1 ]; then
  echo "Kullanıcı adı: admin"
  echo "Geçici parola: $ADMIN_PAROLA     (ilk girişte değiştirmeniz istenecek; bu parolayı bir yere not edin, tekrar gösterilmez)"
else
  echo "Uygulamanın hazır olduğu doğrulanamadı. Günlüğe bakın:  docker compose logs --tail=50 app"
  echo "(Başlangıç parolası .env içinde duruyor: ADMIN_PASSWORD)"
fi
echo "Yedekler     : $YEDEK (her gece; bunları sunucu dışına da kopyalayın)"
echo "İlk açılışta https sertifikası birkaç dakika içinde otomatik alınır."
