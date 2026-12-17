# gitlab-expose

Self-hosted **GitLab CE** on a home server, exposed to the internet
through a **Cloudflare Tunnel** — because the ISP puts the connection
behind **CGNAT**, so classic DDNS+port-forwarding (path A) is impossible
on IPv4. Concrete host values (names, IPs, tailnet) live in the
gitignored `instance.env` — see `instance.env.example`.

Audience: personal + a few collaborators. A **Tailscale** fallback is
documented in `docs/fallback-tailscale.md`. SIP test infra can share the
machine — see `docs/sip.md`.

## Why this path

Measured 2026-11-26 (first measured 2026-11-15):

- The router's WAN address (asked via NAT-PMP) is private while the public
  egress IP differs — **CGNAT confirmed** (both values in `instance.env`).
  Nothing forwarded on the router can reach the internet. Path A is dead
  until/unless the ISP sells a public IP (~$1–3/mo) — then the
  router-DDNS section of `docs/domain-options.md` covers it.
- GitLab omnibus fits a small home server — the setup script adds a 4 GB
  swapfile, validated on an 8 GB-class machine.
- Cloudflare Tunnel = outbound-only QUIC connection, works under any NAT,
  auto TLS, free. Costs: needs a domain on Cloudflare DNS (free domains
  documented in `docs/domain-options.md`), 100 MB/request upload cap on the
  free plan, HTTP/TCP only (no git-over-SSH publicly — SSH works on
  tailnet/LAN).
- Tailscale fallback = `*.ts.net` name, tailnet-only by default; Funnel
  variant documented but hairpins through relays.

## Architecture

```
internet ──https──> git.<domain>  (Cloudflare edge, free plan)
                          │ QUIC/HTTP2 tunnel (outbound from <host>)
                    cloudflared (systemd)
                          │ http://localhost:8081
                    gitlab container nginx (plain HTTP)
                          │ omnibus: workhorse → puma → postgres/redis (all in-container)
```

Nothing listens on the LAN except loopback-bound ports: `:8081` (HTTP) and
`:2222` (gitlab-sshd). No router changes. No inbound firewall holes.

## Deploy

Prereqs **you** must do first (can't be automated):

1. **Domain** — register a free one per `docs/domain-options.md` (pp.ua via
   nic.ua is fastest; eu.org is the slower backup), add it to a free
   Cloudflare account, set the assigned nameservers at the registrar.
2. Have SSH access to the host (`ssh <ssh-alias>` — alias in `instance.env`).
3. `cp instance.env.example instance.env` and fill in your values — the
   `<host>`/`<ssh-alias>`/`<node>`/`<tailnet>`/`<lan-*>`/`<router-ip>`
   placeholders stand for what's in there. `<domain>` is the registered
   domain; GitLab's hostname is `git.<domain>`, set as `GITLAB_DOMAIN` in
   `gitlab/.env` below.

Then from your workstation:

```bash
# from inside the clone (any subdirectory works) — uploads tracked files at
# HEAD plus instance.env; host-side gitlab/.env is never touched by the
# upload (it lives only on the host). Re-running overwrites in place;
# wiping ~/gitlab-expose first removes gitlab/.env too — back it up.
ssh <ssh-alias> 'mkdir -p gitlab-expose'
git -C "$(git rev-parse --show-toplevel)" archive --format=tar HEAD | ssh <ssh-alias> 'tar -xf - -C gitlab-expose'
scp "$(git rev-parse --show-toplevel)/instance.env" <ssh-alias>:gitlab-expose/instance.env
ssh <ssh-alias> 'cd gitlab-expose && cp -n gitlab/.env.example gitlab/.env'
# edit gitlab/.env on <host>: GITLAB_DOMAIN=git.<domain>
ssh <ssh-alias> 'cd gitlab-expose && bash scripts/setup.sh'
```

The script (asks for the sudo password): installs Docker, creates a
4 GB swapfile, starts GitLab, installs cloudflared, walks the interactive
tunnel steps (`cloudflared tunnel login` opens a browser — pick your domain's
zone), installs the systemd service, disables suspend. A second route exists
— GitLab CE as a rootless Podman container, no sudo needed after the
one-time install — in `docs/podman.md`; prefer it when the host is
administered without a sudo password or already runs Podman for CI.

GitLab's first boot takes 5–10 min. Then:

```bash
ssh <ssh-alias> 'sudo docker exec gitlab cat /etc/gitlab/initial_root_password'
# open https://git.<domain>, sign in as root, change the password
```

Signup is disabled in config — create users via Admin → Users → New user,
or through the API (`docs/users.md`: accounts, roles, tokens, and the
expired-password trap after an admin reset).

## Files

- `gitlab/docker-compose.yaml` — gitlab-ce 19.6.2-ce.0, `container_name: gitlab`,
  loopback HTTP + LAN/tailnet SSH ports, omnibus config (proxy mode, no signup,
  RAM tuning)
- `gitlab/.env.example` → copy to `gitlab/.env`, set `GITLAB_DOMAIN` (must live
  next to the compose file — that's where compose reads it)
- `gitlab/gitlab.container.example` — quadlet for the rootless-Podman route
  (`docs/podman.md`)
- `instance.env.example` → copy to `instance.env` (gitignored): the concrete
  values the `<host>`/`<ssh-alias>`/`<node>`/`<tailnet>`/`<lan-host>`/
  `<lan-ip>`/`<router-ip>` placeholders stand for
- `cloudflared/config.yml` — ingress template (filled by the setup script)
- `scripts/setup.sh` — the whole machine-side setup
- `docs/domain-options.md` — free domain routes (pp.ua, eu.org), why shared
  DDNS can't work with Cloudflare, router-bundled DDNS (ASUS example)
  middle option, paid fallback
- `docs/fallback-tailscale.md` — switch to Tailscale if CF fails
- `docs/podman.md` — alternative deploy: GitLab CE as a rootless Podman
  container (quadlet + systemd user unit) instead of Compose
- `docs/verify.md` — health checks
- `docs/upgrade.md` — upgrading the instance: path stops, backup, quadlet
  tag bump, rollback
- `docs/users.md` — administering users: create, reset a password, roles,
  tokens, service accounts, block and delete
- `docs/labels.md` — label taxonomy across instances: scopes, copying a
  set between instances, applying labels to work items
- `docs/runner.md` — CI runner on the same host: rootless Podman + user
  service, group scope, which URL jobs clone from, known network issues
- `runner/` — `gitlab-runner.service` (systemd user unit) and
  `config.toml.example` for it
- `docs/feeds.md` — GitLab Atom/iCal feeds, feed token, desktop notifications
- `docs/sip.md` — why a test SIP stack needs no tunnel over tailnet, and
  what public SIP still requires
- `tools/gitlab-feed-notify.py` — polls `.atom` feeds → macOS notifications
  (optional 5-min LaunchAgent; see `docs/feeds.md`)
- `tools/gitlab-keychain-probe.py` — probes Keychain-stored GitLab tokens
  against an instance's API (validity, PAT scopes/expiry, admin); docstring
  has the usage, the cross-instance rule, and the `--resolve` VPN workaround

## Notes / gotchas

- **Git over SSH publicly won't work** through CF Tunnel (HTTP-only). Public
  collaborators clone/push over `https://git.<domain>/...`. SSH clone works
  on the tailnet/LAN as `ssh://git@<host>:2222/...` — see `docs/verify.md`.
- **CF free plan: 100 MB per request body.** Clones/pulls are fine (large
  *responses* are unlimited). **Pushes >~100 MB get HTTP 413** — git
  smart-HTTP doesn't chunk. Workarounds: push incrementally (each POST only
  carries new objects), use SSH over the tailnet for big pushes, or upgrade
  CF plan. Same ceiling hits LFS uploads, project imports, and CI artifacts.
- **Container registry** is disabled (saves RAM). To enable later: set
  `registry['enable']=true`, `registry_external_url 'https://registry.<domain>'`,
  `registry['nginx']['listen_port']=5050`, `registry['nginx']['listen_https']=false`,
  add a second ingress + DNS route in cloudflared — and remember registry
  pushes have the same 100 MB cap.
- **WebSockets work** through the tunnel (ActionCable/GraphQL subscriptions) —
  cloudflared proxies them natively; no config needed.
- **CI needs a runner** — none is started by the compose file, so jobs stay
  `pending` until one is registered. It connects outbound only (no inbound
  hole) and normally uses the public hostname. Rootless setup on the same
  host, URL choice and the Ubuntu 26.04 Podman network bug: `docs/runner.md`.
- Cloudflare ToS has historically restricted "disproportionate non-HTML"
  serving — GitLab is mostly HTML/API so the risk is low, but it's a
  ToS gray zone to be aware of.
- **Russia reachability** — tested 2026-11-26 from a Russian ISP: Cloudflare
  edge works fine (TLS 1.3, HTTP/2, multi-MB transfers). RF filtering of
  Cloudflare has come and gone since 2024 and varies by ISP, so treat CF as
  *probably* fine for RF users today, not guaranteed. Where CF is blocked,
  Tailscale (`docs/fallback-tailscale.md`) is the reliable path.
- GitLab omnibus first boot is slow; watch `docker compose logs -f gitlab`.
- Laptop-as-server: suspend is masked and lid-close ignored — keep it on AC
  and prefer Ethernet to Wi-Fi. Verify the lid rule took:
  `busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager HandleLidSwitch`
  → `s "ignore"`.

## Backups

GitLab's only backup mechanism is `gitlab-backup create` inside the container —
cron it once the instance holds real data (on the rootless Podman route the
cron line differs — `docs/podman.md`):

```bash
# on <host>, e.g. nightly at 04:00, artifacts land in /var/opt/gitlab/backups
0 4 * * * root docker exec gitlab gitlab-backup create CRON=1
```

Restore is `gitlab-backup restore <timestamp>` — test it once before trusting it.
