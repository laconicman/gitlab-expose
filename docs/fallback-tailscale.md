# Fallback: Tailscale instead of Cloudflare Tunnel

If the Cloudflare path fails (domain hassles, ToS worries, CF outage) — or
is unreachable from a collaborator's network (Cloudflare filtering in
Russia has fluctuated since 2024; see the README gotchas) — the same GitLab
container works unchanged behind **Tailscale**: no public exposure at all,
tailnet devices only. Differences vs the CF path:

| | Cloudflare Tunnel | Tailscale |
|---|---|---|
| Reachability | anyone on the internet | tailnet devices only (or Funnel for public) |
| URL | `https://git.<domain>` | `https://<node>.<tailnet>.ts.net` (auto cert) |
| Cost | free domain needed | $0, no domain |
| git-over-SSH public | no | no (tailnet SSH on :2222 yes) |
| Anonymous public links | yes | no (Funnel variant possible, relay-hairpinned) |

## Flip procedure

The container config already speaks plain HTTP on `127.0.0.1:8081` — exactly
what `tailscale serve` wants as a backend.

1. Install + join tailnet on pac-audit (same as `nextcloud-expose` did):

   ```bash
   curl -fsSL https://tailscale.com/install.sh | sudo sh
   sudo tailscale up        # prints a login URL — open it, join the tailnet
   ```

   Node name will be `pak-audit.<tailnet>.ts.net` — confirm with
   `sudo tailscale status`.

2. Point GitLab at the ts.net name. Edit `gitlab/docker-compose.yaml`:
   `hostname:` and `external_url` use `${GITLAB_DOMAIN}` — set
   `GITLAB_DOMAIN=pak-audit.<tailnet>.ts.net` in `.env` and recreate:

   ```bash
   cd gitlab && sudo docker compose up -d
   ```

   (`external_url 'https://…ts.net'` already matches — serve terminates TLS.)

3. Expose HTTPS:

   ```bash
   sudo tailscale serve --bg http://127.0.0.1:8081
   sudo tailscale serve status    # expect https:443 -> http://127.0.0.1:8081
   ```

   `tailscale serve` gets an automatic Let's Encrypt cert for the ts.net name.

4. Git-over-SSH already works: container sshd is on host `:2222`, reachable on
   the tailnet IP. Clone as `ssh://git@pak-audit.<tailnet>.ts.net:2222/group/repo.git`.

## If both CF and Tailscale are wanted

They coexist fine on different names: CF tunnel keeps `git.<domain>`,
tailscale serve can mount the same `:8081` backend — but `external_url` can
only advertise ONE canonical URL (clone links point there). Pick the public
domain as canonical if CF stays; ts.net is just an additional access path.
