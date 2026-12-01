# Verify

After `scripts/setup.sh` + GitLab first boot (~5–10 min, watch
`sudo docker compose -f gitlab/docker-compose.yaml logs -f gitlab` for
"GitLab is up and running"). On the rootless Podman route the `docker`/
`docker compose` commands below have podman equivalents — see
[podman.md](podman.md#commands-that-differ-from-the-docker-route).

## On `<host>` (`ssh <ssh-alias>`)

```bash
sudo docker ps --filter name=gitlab        # gitlab/gitlab-ce Up, healthy eventually
sudo docker exec gitlab gitlab-ctl status  # all services run
sudo cat /etc/gitlab/initial_root_password # one-time root password (file is deleted after first login change)
sudo cloudflared tunnel list               # gitlab tunnel present
systemctl is-active cloudflared            # active
curl -sI -H "Host: ${GITLAB_DOMAIN}" http://127.0.0.1:8081 | head -1   # 302 → sign_in (Host header needed — GitLab blocks unknown hosts)
systemctl is-enabled cloudflared docker    # both enabled
```

## From the internet (any device, no VPN)

```bash
curl -sI https://git.<domain>         # 200/302 via Cloudflare, valid cert
```

- Browser → sign in as `root` with the initial password → **change it**
- Admin → Users → New user (signup is disabled by config — this is the only way in)
- Create a project, push over HTTPS:
  `git clone https://git.<domain>/<group>/<repo>.git`
- Push a commit — exercises git smart-HTTP through the tunnel end to end
- Check **Admin → Monitoring → System info / Gitaly** for obvious errors;
  RAM: `free -h` on `<host>` should stay >1 GB available (tuning should hold)

## SSH clone (LAN / tailnet only — not via Cloudflare)

```bash
# on <host> itself or any tailnet/LAN device:
git clone ssh://git@127.0.0.1:2222/<group>/<repo>.git   # from <host>
git clone ssh://git@<node>.<tailnet>.ts.net:2222/<group>/<repo>.git  # via tailnet
```

GitLab's clone-URL UI should advertise `ssh://git@git.<domain>:2222/...` —
`gitlab_shell_ssh_port = 2222` in the compose config handles this. If the UI
shows plain `:22` instead, note it in the project log.

## Push-size ceiling (expected limitation)

Pushes over ~100 MB will fail with `RPC failed; HTTP 413` — that's Cloudflare's
free-plan request-body limit, not a bug. Verify the boundary is understood:

```bash
dd if=/dev/zero of=big.bin bs=1M count=150
git add big.bin && git commit -m test && git push   # expect 413
# workaround: push incrementally, or use SSH over tailnet/LAN
git push origin HEAD~1:refs/heads/big-test && git push origin big-test:refs/heads/big-test
```

Then delete the test branch. Clones of any size should work fine (response
bodies aren't limited).

## Negative checks

- `http://<lan-ip>:8081` from LAN must **fail** — `:8081` is bound to
  loopback only, so nothing off-host can reach it.
- `https://git.<domain>` must fail for unauthenticated sign-up attempts —
  sign-up form shouldn't exist (`gitlab_signup_enabled=false`).
- Any hostname other than `git.<domain>` on the tunnel → CF 404 page.

## If something's broken

- GitLab unreachable via domain but `curl 127.0.0.1:8081` works → cloudflared:
  `journalctl -u cloudflared -n 50`, `cloudflared tunnel info gitlab`.
- Redirect loop http↔https in browser → proxy headers issue; check
  `trusted_proxies` covers the docker gateway IP (`docker inspect gitlab` →
  network subnet).
- OOM / slowness → `free -h`, `docker stats`; swap should be active
  (`swapon --show`).
