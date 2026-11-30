# SIP test infra on the same machine — why it needs no tunnel (for now)

A *test* SIP stack (Asterisk/FreeSWITCH or similar) may share this machine
later. Key insight: **a private overlay already carries UDP**.

- Tailscale is WireGuard — arbitrary UDP between tailnet devices just works.
  Asterisk on `<host>`'s tailnet IP (`100.x.y.z`) is reachable from any
  tailnet device on UDP 5060 + the RTP port range with **zero port
  forwarding, zero tunnel config, zero public exposure**.
- Cloudflare Tunnel and Tailscale *Funnel* are HTTP/TCP-only — they can never
  carry SIP/RTP. But the tailnet path doesn't need them: tailnet devices
  reach `<host>`'s real tailnet IP directly.
- For a *test* lab this is ideal: your softphone on your phone/laptop joins
  the tailnet, points at `sip:<node>.<tailnet>.ts.net` (or the 100.x IP),
  done.

## When public SIP becomes real

If SIP ever needs to talk to the *public* internet (real trunk, outside
callers), the CGNAT wall returns — UDP can't ride Cloudflare Tunnel, and
Funnel is TCP-only. The options then:

1. **VPS front door** (~$4/mo): WireGuard `<host>`↔VPS, VPS forwards UDP
   5060 + RTP range down the tunnel, or run the SBC *on* the VPS (it's an
   edge device by definition). The only tunnel-based path that carries UDP.
2. **IPv6 pinhole** ($0): only if `<host>` has global v6 and the router's
   IPv6 firewall allows inbound pinholes — SIP-over-IPv6 then works
   directly for v6-capable peers.
   Test first — ISP IPv6/firewall policies vary.
3. **ISP public IP** (~$1–3/mo): converts to classic path A — forward UDP
   5060 + RTP on the router; disable SIP ALG (it mangles SIP).

For now: build the SIP test on the tailnet path. If/when it graduates to
public, the VPS option is already documented as the upgrade.
