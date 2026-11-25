# Domain options for the Cloudflare Tunnel

Cloudflare Tunnel requires the hostname's DNS to live in a **Cloudflare zone**
— i.e., a domain you control whose nameservers point at Cloudflare. Shared/free
DDNS subdomains (DuckDNS, afraid.org, No-IP) **cannot** be delegated to
Cloudflare, so they are out. What remains:

## 1. Free delegated domains — try first

### pp.ua (recommended first try)

- Free `.pp.ua` domains from **nic.ua** (Ukrainian NIC). Registration is free
  and fast — needs a nic.ua account (email signup).
- Full NS control → add the domain to Cloudflare (free plan), Cloudflare
  assigns two nameservers, set them at nic.ua.
- Caveats: nic.ua account may ask for phone verification; the service is
  Ukrainian — fine technically, just know who you're registering with.
- Example flow: register `something.pp.ua` → nic.ua → DNS records →
  "change nameservers" → paste the two `*.ns.cloudflare.com` CF gives you.

### eu.org (backup)

- Free subdomains under `eu.org`, run by nic.cz. Requests are **manually
  approved** — historically minutes to a few days; sometimes longer.
- Proper DNS delegation supported → works with Cloudflare.
- Request at `nic.eu.org` → "Dynamic DNS"/subdomain request → wait for the
  approval email → then same NS-to-Cloudflare step.

### DigitalPlat free domains (us.kg, dpdns.org, …)

- Free domains via DigitalPlat. **Risky**: the program has had mass abuse
  suspensions; domains have been pulled before. Documented for completeness —
  I'd not build on it unless pp.ua/eu.org both fail.

## 2. Middle option — ASUS `*.asuscomm.com`

The ASUS router (192.168.50.1) offers free DDNS hostnames
(`yourname.asuscomm.com`) that track the WAN IP automatically.

**Why it can't work here**: DDNS resolves to the router's WAN IP — which is
the *private* CGNAT address `10.76.119.181`. The name would resolve to an
address nobody on the internet can route to. It becomes useful only if the
ISP later sells you a public IP — at that point path A (DDNS + port forward,
see `nextcloud-expose/docs/alternatives.md` §A/F) opens up and no tunnel is
needed at all.

## 3. Paid fallback — ~$10/yr

Any cheap TLD at **Cloudflare Registrar** (at-cost pricing, no markup):
`.xyz`, `.site`, `.top` run ~$1–3 first year, `.com` ~$10/yr. Buy → the
domain is already on Cloudflare DNS → skip the NS step entirely.

Non-Cloudflare registrars also work — you just point NS at Cloudflare after
adding the site (free plan).

## What NOT to bother with

- **DuckDNS / afraid.org FreeDNS / No-IP / Dynu** — great DDNS, but their
  shared domains can't become Cloudflare zones. (afraid.org *can* delegate
  some custom domains you own, which lands you back at "buy a domain".)
- **nip.io / sslip.io style wildcard DNS** — resolves an IP embedded in the
  name; your IP is CGNAT-private, so meaningless here.

## After the domain resolves on Cloudflare

1. Cloudflare dashboard → **Zero Trust** → Networks → Tunnels (or let
   `cloudflared tunnel login` in the setup script do it via CLI).
2. The setup script creates the tunnel, routes `git.<domain>` DNS to it, and
   installs the systemd service. See `scripts/pac-audit-setup.sh` §5.
