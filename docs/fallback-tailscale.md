# Fallback: Tailscale instead of Cloudflare Tunnel

If the Cloudflare path fails (domain hassles, ToS worries, CF outage) — or
is unreachable from a collaborator's network (Cloudflare filtering in
Russia has fluctuated since 2024; see the README gotchas) — the same GitLab
container works unchanged behind **Tailscale**: no public exposure at all,
tailnet devices only. For RF-located users Tailscale is often the *primary*
path, not the fallback — WireGuard + DERP relays work where CF gets
filtered. Differences vs the CF path:

| | Cloudflare Tunnel | Tailscale |
|---|---|---|
| Reachability | anyone on the internet | tailnet devices only (or Funnel for public) |
| URL | `https://git.<domain>` | `https://<node>.<tailnet>.ts.net` (auto cert) |
| Cost | free domain needed | $0, no domain |
| git-over-SSH public | no | no (tailnet SSH on :2222 yes) |
| Anonymous public links | yes | no (Funnel variant possible, relay-hairpinned) |

## One-time: Tailscale account + tailnet

1. **Sign up** at `login.tailscale.com` — Google / Microsoft / GitHub
   account or plain email works; the free Personal plan needs no card and
   covers a small team (~100 devices).
2. **Name the tailnet** — first login asks for a tailnet name; you get
   `<name>.ts.net` (e.g. `taila1b2c.ts.net`). Every node URL is
   `<machine>.<name>.ts.net` — write it down.
3. **Enable HTTPS certificates** — admin console → **DNS** → *HTTPS
   Certificates* → **Enable** (Let's Encrypt). Without this,
   `tailscale serve`/`cert` cannot issue the `*.ts.net` certificates — the
   step everyone misses.
4. **ACLs** — the default policy allows all traffic inside the tailnet,
   which is what we want. Tighten later under *Access controls* if needed.

## Mate access — pick one

- **Invite them as users** (simplest): admin console → *Users* → *Invite
  users* → mates install the Tailscale client and log in; their devices
  join your tailnet and reach `https://pak-audit.<name>.ts.net` directly.
- **Share just the node** (more private): don't invite; on the machine's
  page in the admin console use *Share* — mates keep their own tailnets
  and get access to only that node. Revocable individually.

Either way the mate-side setup is identical: install the client
(macOS/Windows/Linux/iOS/Android), log in, done — no ports, no config.

## Flip procedure

The container config already speaks plain HTTP on `127.0.0.1:8081` — exactly
what `tailscale serve` wants as a backend.

1. Install + join tailnet on pac-audit:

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

## Day-to-day

- Mate opens `https://pak-audit.<name>.ts.net` — valid cert, no warnings.
- `git clone https://pak-audit.<name>.ts.net/group/repo.git` — clone URLs
  in the UI are already correct because `external_url` says ts.net.
- `sudo tailscale serve status` / `sudo tailscale serve reset` — inspect or
  remove the exposure.
- If pac-audit is reinstalled or rejoins under a new node name, re-run
  `tailscale serve` and tell mates the new URL.
- Under hard NAT Tailscale falls back to encrypted DERP relays automatically
  — slower, but works from anywhere including RF mobile networks.

## If both CF and Tailscale are wanted

They coexist fine on different names: CF tunnel keeps `git.<domain>`,
tailscale serve can mount the same `:8081` backend — but `external_url` can
only advertise ONE canonical URL (clone links point there). Pick the public
domain as canonical if CF stays; ts.net is just an additional access path.
