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
   `<tailnet>.ts.net` (e.g. `taila1b2c.ts.net`). Every node URL is
   `<node>.<tailnet>.ts.net` — write it down. The suffix is auto-assigned
   and unrelated to your login: account `you@gmail.com` can live on
   `<tailnet>.ts.net` — node FQDNs always use the *tailnet* domain, never
   the account name.
3. **Enable HTTPS certificates** — admin console → **DNS** → *HTTPS
   Certificates* → **Enable** (Let's Encrypt). Without this,
   `tailscale serve`/`cert` cannot issue the `*.ts.net` certificates — the
   step everyone misses. Enable **MagicDNS** too (admin console → DNS) —
   tailnet clients resolve `<node>.<tailnet>.ts.net` through it, and the
   handshake check below needs it (without MagicDNS, verify with
   `curl -v --resolve <node>.<tailnet>.ts.net:443:<100.x IP>` instead).
   Verify by handshake, not by status:
   `curl -v https://<node>.<tailnet>.ts.net` — an `internal error` TLS
   alert means no cert (first handshake may take ~a minute to provision).
   `CertDomains` in `tailscale status --json` stayed `null` even with
   working certs — don't rely on it.
4. **ACLs** — the default policy allows all traffic inside the tailnet,
   which is what we want. Tighten later under *Access controls* if needed.

## Mate access — pick one

- **Invite them as users** (simplest): admin console → *Users* → *Invite
  users* → mates install the Tailscale client and log in; their devices
  join your tailnet and reach `https://<node>.<tailnet>.ts.net` directly.
- **Share just the node** (more private): don't invite; on the machine's
  page in the admin console use *Share* — mates keep their own tailnets
  and must **accept the share** before it activates. Revocable individually.

Either way the mate-side setup is identical: install the client
(macOS/Windows/Linux/iOS/Android), log in, done — no ports, no config.

## Flip procedure

The container config already speaks plain HTTP on `127.0.0.1:8081` — exactly
what `tailscale serve` wants as a backend.

1. Install + join tailnet on `<host>`:

   ```bash
   curl -fsSL https://tailscale.com/install.sh | sudo sh
   sudo tailscale up        # prints a login URL — open it, join the tailnet
   ```

   Node name will be `<node>.<tailnet>.ts.net` — confirm with
   `sudo tailscale status`.

2. Point GitLab at the ts.net name. Edit `gitlab/docker-compose.yaml`:
   `hostname:` and `external_url` use `${GITLAB_DOMAIN}` — set
   `GITLAB_DOMAIN=<node>.<tailnet>.ts.net` in `.env` and recreate:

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
   the tailnet IP. Clone as `ssh://git@<node>.<tailnet>.ts.net:2222/group/repo.git`.

## No client installs at all: Funnel

`tailscale serve` is tailnet-only — mates still need the app. **Funnel**
publishes the same backend to the *public internet* on the ts.net name —
no domain, no client software:

```bash
sudo tailscale funnel --bg 8081
sudo tailscale funnel status    # expect "Funnel on" + the public URL
```

Prereqs and limits:

- Tailnet policy must grant the attribute — admin console → *Access
  controls* → `nodeAttrs` needs `{"target": ["autogroup:member"],
  "attr": ["funnel"]}` (absent by default on older tailnets).
- **HTTPS only**, ports **443, 8443, 10000** — no raw TCP, so **no SSH**:
  git clone works over HTTPS, `ssh://` clone does not. For public SSH use
  the tailnet or the direct-IPv6 path instead.
- Name stays `<node>.<tailnet>.ts.net` — Funnel does not do custom domains.
- Public DNS for a funnel node resolves to Tailscale ingress IPs
  (`240.0.0.x`), which answer :80 with an http→https redirect; tailnet
  clients still get the `100.x` address via MagicDNS.
- Public clients aren't tailnet peers, so traffic hairpins through
  Tailscale's DERP relays — extra latency; fine for a few mates, think
  twice for heavy git traffic.
- Same auto Let's Encrypt cert — requires HTTPS Certificates enabled above.
- **Backend redirects matter**: if the app emits `http://` Location
  headers (e.g. GitLab `external_url 'http://…'`), each one costs an extra
  bounce off the funnel edge. Set `external_url` to the `https://` ts.net
  name for clean redirects and correct clone URLs.
- It publishes the sign-in page to the whole internet — `sudo tailscale
  funnel reset` removes it; treat as a stopgap, not production.

## Day-to-day

- Mate opens `https://<node>.<tailnet>.ts.net` — valid cert, no warnings.
- `git clone https://<node>.<tailnet>.ts.net/group/repo.git` — clone URLs
  in the UI are already correct because `external_url` says ts.net.
- `sudo tailscale serve status` / `sudo tailscale serve reset` — inspect or
  remove the exposure. `serve reset` and `funnel reset` clear the same
  shared config — resetting either drops both modes.
- `sudo tailscale funnel status` / `sudo tailscale funnel reset` — same for
  the public variant.
- State-changing `tailscale` commands (`serve`, `cert`, `funnel`) need root,
  or run once `sudo tailscale set --operator=$USER` so the CLI works
  unprivileged.
- If `<host>` is reinstalled or rejoins under a new node name, re-run
  `tailscale serve` — it restores only tailnet-private access. If the node
  was publicly exposed, re-run `tailscale funnel --bg <port>` as well (it
  needs the `funnel` nodeAttr in tailnet policy) — don't funnel a
  serve-only node by reflex. A new node name means a new funnel URL to
  give mates.
- Under hard NAT Tailscale falls back to encrypted DERP relays automatically
  — slower, but works from anywhere including RF mobile networks.

## If both CF and Tailscale are wanted

They coexist fine on different names: CF tunnel keeps `git.<domain>`,
tailscale serve can mount the same `:8081` backend — but `external_url` can
only advertise ONE canonical URL (clone links point there). Pick the public
domain as canonical if CF stays; ts.net is just an additional access path.
