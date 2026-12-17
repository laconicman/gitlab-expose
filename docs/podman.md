# GitLab under rootless Podman (quadlet)

The repo's main path is `scripts/setup.sh`: GitLab CE in Docker Compose
behind cloudflared, all under sudo — that Docker route is documented in
the [README](../README.md) Deploy section and [docs/verify.md](verify.md).
A second route exists and is what a live install runs: **GitLab CE itself
as a rootless Podman container**,
supervised by a systemd *user* unit that Podman generates from a
[quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
— `~/.config/containers/systemd/gitlab.container`. This page documents that
route; `scripts/setup.sh` and `gitlab/docker-compose.yaml` do not apply to
it. Placeholders are those of `instance.env.example`.

## Docker route vs Podman route

| | Compose (main) | Podman quadlet |
|---|---|---|
| Engine | rootful Docker, `docker` group | rootless Podman, own user only |
| GitLab config | `GITLAB_OMNIBUS_CONFIG` env in compose | `gitlab.rb` bind-mounted read-only |
| Supervision | `docker compose up -d`, restart policy | systemd user unit per container, no compose plugin |
| Setup | `scripts/setup.sh` (sudo throughout) | manual, per this page |

Prefer Podman when:

- **No root daemon, no `docker` group** — a container escape or a CI job
  lands in an unprivileged user, not root.
- **Day-2 changes without sudo** — after the one-time package install,
  everything (unit, config, start/stop, image upgrades) is an ordinary user
  operation. Matters when the host is administered remotely or by automation
  that has no sudo password.
- **One runtime on the host** — the same engine then serves the CI runner
  ([docs/runner.md](runner.md)); no second container stack.
- **systemd supervises directly** — the quadlet generates a real unit;
  [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html).

Costs, equally plainly:

- Every step is manual — `scripts/setup.sh` and the compose file are not
  used on this route.
- Rootless networking has its own quirks
  ([podman-run `--network`](https://docs.podman.io/en/latest/markdown/podman-run.1.html#network-mode-net)):
  publishing without an address (`PublishPort=8081:8081`) listens on IPv4
  and IPv6, but IPv6 connections are not forwarded to the container —
  accepted, then reset (measured on a dual-stack Ubuntu 26.04 host, passt
  2026-01-20); a client that prefers the host's AAAA record (e.g. an mDNS
  `.local` name) gets an empty reply — use the IPv4 address or `curl -4`.
  The Ubuntu 26.04 AppArmor/pasta bug in
  [docs/runner.md](runner.md#ubuntu-2604-jobs-fail-with-kill-network-process-permission-denied)
  applies — fix it there before running bridge networks.
- Ports below 1024 cannot be published without extra sysctl in rootless —
  hence 8081 (HTTP) and 2222 (SSH) instead of 80/22.

## Install

Root is needed for the prerequisites only, once — same list as the runner:

- Podman itself: `sudo apt-get install -y podman`.
- Lingering for the user that owns the container, so the user manager (and
  the container) starts at boot and survives logout:
  `sudo loginctl enable-linger <user>` —
  [loginctl(1)](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html).
- Entries for that user in `/etc/subuid` and `/etc/subgid` (`adduser`
  creates them; check with `grep <user> /etc/subuid`).

Then as `<user>` over SSH (`ssh <ssh-alias>`), so `systemctl --user` has a
session:

```bash
mkdir -p ~/.config/containers/systemd ~/gitlab
cp gitlab/gitlab.container.example ~/.config/containers/systemd/gitlab.container
$EDITOR ~/.config/containers/systemd/gitlab.container   # fix the Volume= path, image tag
$EDITOR ~/gitlab/gitlab.rb                              # see below

systemctl --user daemon-reload
# dry-run the generator before starting anything (on some distros the
# binary is /usr/libexec/podman/quadlet — same flags):
/usr/lib/systemd/system-generators/podman-system-generator --user --dryrun
systemctl --user start gitlab
loginctl show-user "$USER" -p Linger   # must be yes
podman ps                              # gitlab up; first boot ~5-10 min
systemctl --user is-enabled gitlab     # "generated" — WantedBy=default.target + linger = starts at boot
```

Two quadlet details: `TimeoutStartSec=900` covers the first start, which
pulls the image inside `ExecStart` past systemd's default 90 s timeout;
and `Network=pasta` pins only the network command — `pasta_options` from
`containers.conf` still apply to the container.

`gitlab.rb` is bind-mounted read-only at `/etc/gitlab/gitlab.rb`, outside
the named volumes — it stays a plain file on the host: edit it, then
`systemctl --user restart gitlab` (the image reconfigures on start). A
single-file bind mount follows the inode, so after an editor that saves by
replacing the file the running container still sees the old content —
`gitlab-ctl reconfigure` inside it would silently apply the old file. The
initial root password is
`podman exec gitlab cat /etc/gitlab/initial_root_password`.

## gitlab.rb

Two points differ from the compose route's `GITLAB_OMNIBUS_CONFIG` block:

- **nginx port.** Omnibus derives nginx's listen port (and TLS) from
  `external_url` unless told otherwise — 443/https for a bare `https://`
  name, the explicit `:port` otherwise. Whatever the container listens on
  must equal the container side of `PublishPort`, here 8081 — so set
  `gitlab_rails['nginx']['listen_port'] = 8081` and
  `gitlab_rails['nginx']['listen_https'] = false` when TLS ends upstream
  (Funnel/serve/cloudflared). Do not publish `8081:80` as the compose file
  does — nothing listens on 80 in the container. A working file — the
  compose block's settings minus the proxy-header lines, port adjusted:

  ```ruby
  external_url 'https://<node>.<tailnet>.ts.net'   # the Funnel name, or https://git.<domain>
  gitlab_rails['nginx']['listen_port'] = 8081
  gitlab_rails['nginx']['listen_https'] = false
  gitlab_rails['gitlab_shell_ssh_port'] = 2222
  gitlab_rails['gitlab_signup_enabled'] = false
  # + the same RAM tuning as the compose block
  ```

- **Proxy lines.** A working install behind Tailscale Funnel runs with
  `external_url` https and `listen_https = false` and *without* the
  compose block's `nginx['proxy_set_headers']`/`real_ip_*` lines —
  sign-in and git over HTTPS work, no redirect loop (measured). The
  price: GitLab logs the proxy's address, not the visitor's. To recover
  client IPs, carry the compose block's `real_ip_*` and
  `proxy_set_headers` lines over — that combination is untested on this
  route. Either way `'::1'` must stay out of
  `gitlab_rails['trusted_proxies']`: it crashed Rails init with
  `IPAddr::AddressFamilyError` on a real install.

## Keep the host awake

`scripts/setup.sh` is not run on this route, so its last step — keep the
host awake — is manual (same drop-in the script writes). Apply it with
`reload` where systemd supports it — confirmed on Ubuntu 26.04 — or SIGHUP
on older systemd, which has no `ExecReload` for logind but rereads its
configuration on the signal; never `restart` systemd-logind, that can kill
graphical sessions:

```bash
sudo mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nIdleAction=ignore\n' \
    | sudo tee /etc/systemd/logind.conf.d/server.conf
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
sudo systemctl reload systemd-logind 2>/dev/null || sudo systemctl kill --kill-who=main --signal=HUP systemd-logind
# verify: busctl get-property org.freedesktop.login1 /org/freedesktop/login1 \
#   org.freedesktop.login1.Manager HandleLidSwitch   →  s "ignore"
```

## Exposure

Same choice as the compose route — cloudflared or Tailscale `serve`/`funnel`
against the published HTTP port; see
[docs/fallback-tailscale.md](fallback-tailscale.md). The example quadlet
keeps the repo's loopback-only invariant: `PublishPort=127.0.0.1:8081:8081`
shows as `127.0.0.1:8081` in `ss -tln`, a request to `127.0.0.1` reaches
the container and one to the LAN address is refused (measured); drop the address and
`:8081` listens on all interfaces, answering plain HTTP on the LAN over
IPv4 — which the compose file never does. `PublishPort=2222:22` stays
unqualified — all interfaces, same as the compose file's git-over-SSH
port. A live install uses Funnel (`tailscale funnel --bg 8081` →
`http://127.0.0.1:8081`), with `external_url` set to the
`https://<node>.<tailnet>.ts.net` name.

## Commands that differ from the Docker route

Every `sudo docker …`/`docker compose …` in README.md and docs/verify.md
has a rootless equivalent, run as the owning user — no sudo, no `docker`
group:

| Docker route | Podman route |
|---|---|
| `sudo docker ps --filter name=gitlab` | `podman ps` |
| `sudo docker exec gitlab gitlab-ctl status` | `podman exec gitlab gitlab-ctl status` |
| `sudo docker exec gitlab cat /etc/gitlab/initial_root_password` (verify.md: `sudo cat /etc/gitlab/initial_root_password`) | `podman exec gitlab cat /etc/gitlab/initial_root_password` |
| `sudo docker compose -f gitlab/docker-compose.yaml logs -f gitlab` (first boot) | `podman logs -f gitlab` or `journalctl --user -u gitlab.service -f` |
| `docker stats` | `podman stats gitlab` |

Backups differ too: the README's root cron line cannot see a user's
rootless containers — put `podman exec gitlab gitlab-backup create CRON=1`
in the owning user's crontab instead; lingering keeps the user manager
and the container up. As on the Docker route, the backup leaves out
`/etc/gitlab/gitlab-secrets.json` (and `gitlab.rb`); without the secrets
file a restore cannot decrypt stored tokens and CI variables — copy it
separately: `podman exec gitlab cat /etc/gitlab/gitlab-secrets.json`.
And verify.md's bridge-subnet check
(`docker inspect gitlab` → which subnet `trusted_proxies` must cover)
has no counterpart — pasta has no bridge network.

## Operate

```bash
systemctl --user status gitlab
journalctl --user -u gitlab.service -f     # or: podman logs -f gitlab
systemctl --user restart gitlab            # after gitlab.rb edits or an image bump
podman pull docker.io/gitlab/gitlab-ce:<new-tag>   # then bump Image= in the quadlet —
                                                   # pull+restart alone keeps the old tag
```

The full upgrade procedure — path stops, backup, CI pause, rollback — is
[docs/upgrade.md](upgrade.md).
