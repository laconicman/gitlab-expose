# Verify

After `scripts/pac-audit-setup.sh` + GitLab first boot (~5–10 min, watch
`sudo docker compose -f gitlab/docker-compose.yaml logs -f gitlab` for
"GitLab is up and running").

## On pac-audit (`ssh nb`)

```bash
sudo docker ps --filter name=gitlab        # gitlab/gitlab-ce Up, healthy eventually
sudo docker exec gitlab gitlab-ctl status  # all services run
sudo cat /etc/gitlab/initial_root_password # one-time root password (file is deleted after first login change)
sudo cloudflared tunnel list               # gitlab tunnel present
systemctl is-active cloudflared            # active
curl -sI http://127.0.0.1:8081 | head -1    # 302 → /users/sign_in (plain HTTP backend alive)
systemctl is-enabled cloudflared docker    # both enabled
```

## From the internet (any device, no VPN)

```bash
curl -sI https://git.<your-domain>         # 200/302 via Cloudflare, valid cert
```

- Browser → sign in as `root` with the initial password → **change it**
- Admin → Users → New user (signup is disabled by config — this is the only way in)
- Create a project, push over HTTPS:
  `git clone https://git.<domain>/<group>/<repo>.git`
- Push a commit — exercises git smart-HTTP through the tunnel end to end
- Check **Admin → Monitoring → System info / Gitaly** for obvious errors;
  RAM: `free -h` on pac-audit should stay >1 GB available (tuning should hold)

## SSH clone (LAN / tailnet only — not via Cloudflare)

```bash
# on pac-audit itself or any tailnet/LAN device:
git clone ssh://git@127.0.0.1:2222/<group>/<repo>.git   # from pac-audit
git clone ssh://git@pak-audit.<tailnet>.ts.net:2222/<group>/<repo>.git  # via tailnet
```

GitLab's clone-URL UI should advertise `:2222` — if it shows plain `:22`,
that port is unreachable; clones still work if you add the port manually.
Note this in the project log if the UI port is wrong (omnibus
`gitlab_shell_ssh_port` may need setting — see turn log).

## Negative checks

- `http://192.168.50.129:8081` from LAN must **fail** (loopback-only binding) —
  wait, actually `127.0.0.1:8081` is loopback so LAN can't reach it at all. Good.
- `https://git.<domain>` must fail for unauthenticated sign-up attempts —
  sign-up form shouldn't exist (`gitlab_signup_enabled=false`).
- Any hostname other than `git.<domain>` on the tunnel → CF 404 page.

## If something's broken

- GitLab unreachable via domain but `curl 127.0.0.1:8081` works → cloudflared:
  `journalctl -u cloudflared -n 50`, `cloudflared tunnel info gitlab`.
- Redirect loop http↔https in browser → proxy headers issue; check
  `trusted_proxies` covers the docker gateway IP (`docker inspect gitlab` →
  network subnet) — see turn log for what was needed.
- OOM / slowness → `free -h`, `docker stats`; swap should be active
  (`swapon --show`).
