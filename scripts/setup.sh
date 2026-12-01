#!/usr/bin/env bash
# Sets up Docker + GitLab CE + cloudflared on a Debian/Ubuntu host.
# Run as the unprivileged user — it asks for your sudo password where needed:
#     cd gitlab-expose && cp gitlab/.env.example gitlab/.env   # edit GITLAB_DOMAIN first
#     bash scripts/setup.sh
# Idempotent: each step skips itself when already done.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_DIR/gitlab/.env"   # must live next to docker-compose.yaml — compose reads it there

# --- preflight -----------------------------------------------------------------
if [ ! -f "$ENV_FILE" ]; then
    echo "ERROR: $ENV_FILE missing. Run: cp gitlab/.env.example gitlab/.env && \$EDITOR gitlab/.env" >&2
    exit 1
fi
# shellcheck disable=SC1090
set -a; . "$ENV_FILE"; set +a
: "${GITLAB_DOMAIN:?GITLAB_DOMAIN not set in .env}"

echo "==> 1/6  Docker"
if command -v docker >/dev/null 2>&1; then
    echo "     already installed: $(docker --version)"
else
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker "$USER"
    echo "     added '$USER' to group 'docker' (this script uses sudo docker regardless)"
fi
if ! sudo docker compose version >/dev/null 2>&1; then
    sudo apt-get update && sudo apt-get install -y docker-compose-plugin
    echo "     installed docker-compose-plugin"
fi

echo "==> 2/6  Swap (4G — headroom for GitLab + future services on ≤8 GB hosts)"
if swapon --show | grep -q .; then
    echo "     swap already active: $(swapon --show=NAME,SIZE --noheadings)"
else
    sudo fallocate -l 4G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null
    sudo swapon /swapfile
    grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
    echo "     created /swapfile 4G, enabled, fstab'd"
fi

echo "==> 3/6  GitLab CE (docker compose up — first boot takes ~5-10 min)"
cd "$REPO_DIR/gitlab"
sudo docker compose up -d
sudo docker compose ps
echo "     logs if needed:  sudo docker compose -f $REPO_DIR/gitlab/docker-compose.yaml logs -f gitlab"

echo "==> 4/6  cloudflared"
if command -v cloudflared >/dev/null 2>&1; then
    echo "     already installed: $(cloudflared --version | head -1)"
else
    # official apt repo (docs: pkg.cloudflare.com) — "any" suite works on all Debian/Ubuntu
    sudo mkdir -p --mode=0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
    echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' \
        | sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null
    sudo apt-get update
    sudo apt-get install -y cloudflared
    echo "     installed: $(cloudflared --version | head -1)"
fi

echo "==> 5/6  Tunnel setup (interactive bits marked >>>)"
if [ ! -f "$HOME/.cloudflared/cert.pem" ]; then
    echo ">>> run:  cloudflared tunnel login"
    echo ">>>        a browser opens — pick the zone for your domain, cert.pem lands in ~/.cloudflared"
    cloudflared tunnel login
fi
TUNNEL_NAME="gitlab"
TUNNEL_ID="$(cloudflared tunnel list 2>/dev/null | awk -v n="$TUNNEL_NAME" '$2==n {print $1}' | head -1)"
if [ -z "${TUNNEL_ID:-}" ]; then
    echo ">>> creating tunnel '$TUNNEL_NAME' (uses cert.pem credentials)"
    cloudflared tunnel create "$TUNNEL_NAME"
    TUNNEL_ID="$(cloudflared tunnel list | awk -v n="$TUNNEL_NAME" '$2==n {print $1}' | head -1)"
fi
[ -n "${TUNNEL_ID:-}" ] || { echo "ERROR: could not determine tunnel ID" >&2; exit 1; }
echo "     tunnel: $TUNNEL_ID"

sudo mkdir -p /etc/cloudflared
sudo cp "$HOME/.cloudflared/${TUNNEL_ID}.json" /etc/cloudflared/
sed -e "s/__TUNNEL_ID__/${TUNNEL_ID}/g" -e "s/__GITLAB_DOMAIN__/${GITLAB_DOMAIN}/g" \
    "$REPO_DIR/cloudflared/config.yml" | sudo tee /etc/cloudflared/config.yml >/dev/null
sudo chmod 600 /etc/cloudflared/config.yml /etc/cloudflared/${TUNNEL_ID}.json

cloudflared tunnel route dns "$TUNNEL_NAME" "$GITLAB_DOMAIN" \
    || echo "     WARNING: dns route failed or exists — verify: dig +short $GITLAB_DOMAIN"

if ! systemctl is-enabled --quiet cloudflared 2>/dev/null; then
    # --config is explicit: under sudo $HOME=/root and the default lookup would miss /etc/cloudflared
    sudo cloudflared --config /etc/cloudflared/config.yml service install
fi
sudo systemctl enable --now cloudflared
sleep 2
systemctl is-active cloudflared | sed 's/^/     cloudflared service: /'

echo "==> 6/6  Keep the host awake"
sudo mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nIdleAction=ignore\n' \
    | sudo tee /etc/systemd/logind.conf.d/server.conf >/dev/null
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null
# reload where the unit supports it (Ubuntu 26.04); older systemd has no
# logind reload but rereads its config on SIGHUP — never restart, that can
# kill graphical sessions
sudo systemctl reload systemd-logind 2>/dev/null || sudo systemctl kill --kill-who=main --signal=HUP systemd-logind
echo "     suspend masked; lid-close/idle rules active without reboot"

cat <<DONE

Done. Next:
  1. Wait for GitLab first boot:  sudo docker compose -f $REPO_DIR/gitlab/docker-compose.yaml logs -f gitlab
     (look for 'GitLab is up and running' — can take 5-10 min)
  2. Get the initial root password:
       sudo docker exec gitlab cat /etc/gitlab/initial_root_password
  3. Open https://${GITLAB_DOMAIN}  → sign in as root → CHANGE THE PASSWORD
  4. Verify:  docs/verify.md
DONE
