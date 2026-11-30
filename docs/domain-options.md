# Domain options for the Cloudflare Tunnel

Cloudflare Tunnel requires the hostname's DNS to live in a **Cloudflare zone**
— i.e., a domain you control whose nameservers point at Cloudflare.

The technical bar: Cloudflare only onboards an apex that sits **one level
below a Public Suffix List (PSL) entry**. `you.pp.ua`, `you.us.eu.org`,
`you.dpdns.org`, `you.nom.za` all qualify (checked against the live PSL);
`you.duckdns.org` sits *below* the PSL entry `duckdns.org`, so it passes the
mechanical test — but shared DDNS providers give you no NS control, so it
can't be delegated to Cloudflare anyway. Free/shared DDNS subdomains
(DuckDNS, afraid.org, No-IP) are out. What remains:

## 1. Free delegated domains — try first

### pp.ua (recommended first try)

- Free `.pp.ua` domains from **nic.ua** (Ukrainian NIC). Registration *and*
  renewal are free, 1 year at a time — but every order must be **activated
  within hours** by SMS code or the Telegram bot `@ppuabot`; the domain binds
  to the phone number, not the account.
- nic.ua account: confirm email + attach a payment card (identity screening
  only — the domain stays free). Open to non-Ukrainians. Max 3 domains per
  phone per 30 days; WHOIS is always public (no privacy option); the renewal
  window opens ~60 days before expiry — set a reminder.
- Full NS control → add the domain to Cloudflare (free plan), paste the two
  assigned `*.ns.cloudflare.com` nameservers into nic.ua → domain →
  DNS servers/nameservers.
- Example flow: register `something.pp.ua` → activate via SMS/TG → nic.ua →
  nameservers → paste the CF pair.

### eu.org (backup — expect a long, uncertain wait)

- Free names under `eu.org`, run since 1996 by nic.eu.org. Requests are
  **manually approved** — as of late 2025/2026 the queue is measured in
  months, sometimes over a year, with silent rejections. Only submit if you
  can genuinely wait.
- Direct `name.eu.org` is discouraged by their non-proliferation policy —
  register under a delegated second level instead, e.g. `name.us.eu.org`.
  All `*.eu.org` country levels are on the PSL, so Cloudflare still treats
  it as a full domain.
- Catch-22: the request form requires **working nameservers at submit
  time**, and Cloudflare's assigned NS don't serve the zone until it's
  active. Two ways through:
  1. Add `name.us.eu.org` to Cloudflare first (pending zones are allowed),
     copy the two assigned NS, submit the eu.org request with the weakest
     "correctness of server names" check — it may pass since CF nameserver
     hostnames always resolve.
  2. Reliable fallback: park the name on a free DNS host that answers
     immediately (dns.he.net, ClouDNS free tier), get approved, then update
     the nameservers in the nic.eu.org panel to Cloudflare's pair.
- Once approved the domain is yours permanently, free, no renewal.

### DigitalPlat free domains (dpdns.org, qzz.io; us.kg/xx.kg now $2)

- Free domains via DigitalPlat (now "DigitalPlat One"). **Risky**: repeated
  mass-abuse suspensions; domains have been pulled before. Documented for
  completeness — try pp.ua/eu.org/nom.za first.
- Current state (checked 2026-11): `dpdns.org` and `qzz.io` still free;
  `us.kg`/`xx.kg` now cost a one-time $2 plus KYC. Small per-account quota;
  manual renewal ~180 days before expiry.
- Their registration form takes NS records directly — add the (pending)
  domain to Cloudflare first, paste the two assigned NS into the form.
  No eu.org-style catch-22.

### nom.za (possible — moderated, personal names only)

- Free `.nom.za` names from the ZA NIC (`secure.nom.za`). **Moderated**:
  the name must relate to your legal name, one domain per person, manual
  review; non-residents can apply with a passport.
- On the PSL → works with Cloudflare. Caveat: the operator trialled
  ad-supported hosting in 2024 — irrelevant if you only delegate NS to
  Cloudflare, but a single operator's mood is a risk.

### GitHub Student Pack (.me / .tech — real TLD, first year free)

- With active student status: the Pack's Namecheap offer gives a **real**
  `.me` domain (and `.tech` while listed) — a standard registrar domain
  with full NS control, no PSL tricks. Only year one is free (~$15/yr
  renewal after — disable auto-renew or transfer out).
- Verification takes days; only worth it if you're already a student.

## 2. Middle option — router-bundled DDNS (ASUS `*.asuscomm.com`)

Many home routers bundle a free DDNS service — ASUS, for example, offers
`*.asuscomm.com` hostnames that track the WAN IP automatically.

**Why it can't work here**: DDNS resolves to the router's WAN IP — which is
the *private* CGNAT address (measured value in `instance.env`). The name
would resolve to an address nobody on the internet can route to. It becomes
useful only if the ISP later sells you a public IP — at that point path A
(DDNS + port forwarding) opens up and no tunnel is needed at all.

## 3. Paid fallback — ~$10/yr

Any cheap TLD at **Cloudflare Registrar** (at-cost pricing, no markup):
`.xyz`, `.site`, `.top` run ~$1–3 first year, `.com` ~$10/yr. Buy → the
domain is already on Cloudflare DNS → skip the NS step entirely.

Non-Cloudflare registrars also work — you just point NS at Cloudflare after
adding the site (free plan). One middle path: **regery.com** sells `.pp.ua`
for ~$1 first year with free renewals and Alipay — useful if nic.ua's
card-on-file requirement is a problem.

## Cloudflare account + zone setup — concrete steps

Prereq: you've registered (or are about to register) a domain from §1/§3.
**Create the Cloudflare zone before asking eu.org/DigitalPlat for
nameservers** — their forms want the NS pair Cloudflare assigns.

1. **Account**: `dash.cloudflare.com` → Sign up with an email you actually
   check. The Free plan needs no card. (Enable 2FA if you like.)
2. **Add the domain**: Domains → *Onboard a domain* (a.k.a. Add site) →
   enter the apex you registered, e.g. `you.pp.ua` — *not*
   `git.you.pp.ua`; GitLab will be a subdomain inside the zone. Choose plan
   → **Free ($0)**.
3. **DNS scan**: Cloudflare imports existing records — a fresh domain has
   none; just Continue. The tunnel creates its own record later.
4. **Nameservers**: Cloudflare assigns two, e.g. `ada.ns.cloudflare.com` /
   `xxx.ns.cloudflare.com`. Write them down.
5. **Delegate at the registrar**:
   - nic.ua (pp.ua): domain page → change DNS servers/nameservers → paste pair.
   - nic.eu.org: paste pair in the request form, or update NS in the panel
     after approval (catch-22 above).
   - DigitalPlat: NS fields in the registration form.
   - Cloudflare Registrar: nothing to do — already on CF DNS.
6. **Wait for activation**: zone status Pending → **Active** (minutes to
   ~24 h; Cloudflare emails you). Check: `dig +short NS you.pp.ua` should
   return the assigned pair.
7. **SSL/TLS**: leave the defaults — Universal SSL issues the edge
   certificate automatically once the zone is active. (For tunnel
   hostnames the encryption mode is irrelevant: `cloudflared` dials out.)
   Optional RF hedge: disabling TLS 1.3 (SSL/TLS → Edge Certificates) was
   the working mitigation in the 2024–25 blocking wave; TLS 1.3 works from
   RF as of 2026-11, so it's cheap insurance, not a fix.
8. **Zero Trust / tunnel**: the setup script runs `cloudflared tunnel
   login` on `<host>` — it prints a URL; open it in any browser, pick
   your zone, and `cert.pem` lands in `~/.cloudflared` on `<host>`
   (headless is fine — the cert downloads to the machine that ran login).
   Dashboard alternative: Zero Trust → Networks → Tunnels.
9. **DNS route**: `cloudflared tunnel route dns gitlab git.<domain>`
   creates the CNAME `git.<domain>` → `<tunnel-id>.cfargotunnel.com`
   automatically — no manual DNS record needed. Steps 8–9 are what
   `scripts/setup.sh` §5 does for you.
10. **Verify**: `dig +short git.<domain>` → Cloudflare IPs;
    `curl -sI https://git.<domain>` → GitLab sign-in page.

## Exposing with zero client installs — what a domain must provide

Goal: mates reach `https://git.<something>` from a browser/git client with
nothing installed — no Tailscale, no cloudflared. Four architectures:

| Path | Client installs | Domain needed | What you must control | DNS records |
|---|---|---|---|---|
| **A. Cloudflare Tunnel** (this repo) | none | yes — CF zone | nameserver change at registrar (nothing if bought at CF Registrar) | NS pair at registrar; `git.<domain>` CNAME auto-created by `cloudflared tunnel route dns` |
| **B. Tailscale Funnel** | none | **no** | tailnet ACL (`funnel` nodeAttr) | none — `https://<node>.<tailnet>.ts.net`; HTTPS only, ports 443/8443/10000, **no SSH** |
| **C. Plain DNS → `<host>` IPv6** | none | yes — any DNS host | DNS record write access | `AAAA git.<domain>` → host v6; cert via DNS-01 (needs a DNS API: deSEC free tier, Cloudflare, …) |
| **D. VPS relay** | none | yes — any DNS host | DNS `A` record + VPS access | `A git.<domain>` → VPS IP; VPS proxies to `<host>` over WireGuard/Tailscale |

- **A is the plan this repo implements.** `cloudflared` dials *out*, so
  CGNAT is irrelevant; the CF edge terminates TLS (Universal SSL) and
  reaches mates over IPv4 *and* IPv6. Minimum control: **the ability to
  change nameservers** — and it can be narrower than the whole domain only
  on Enterprise: a subdomain zone (`git.<domain>` as its own CF zone) is a
  paid feature. On Free plans the whole domain's NS must move to
  Cloudflare. Pending (unactivated) Free zones are deleted after ~28 days —
  delegate promptly once the zone exists.
- **B needs no domain at all** and works today — see
  `fallback-tailscale.md` §Funnel. Limits: ts.net name only, HTTPS only
  on ports 443/8443/10000 (no SSH — git-over-HTTPS yes, `ssh://` no),
  DERP-relay latency. Stopgap, not production.
- **C is half a solution**: there is no public IPv4 to point an `A` record
  at (CGNAT), so only IPv6-capable mates can connect — v4-only networks
  are locked out entirely — and only if the host actually listens on
  `[::]:443` publicly; an `AAAA` record alone opens no listener. It also
  still needs DNS-01 for the cert — HTTP-01 has no inbound path either —
  and general inbound :443 reachability is unverified: the only observed
  failures were Let's Encrypt validators, which may be ACME-specific DPI.
  Don't build the primary path on it.
- **D** is the escape hatch if Cloudflare itself becomes unacceptable: a
  ~$4/mo VPS with public v4+v6 terminates TLS and proxies to `<host>` over a
  tunnel. You need plain `A`/`AAAA` record control at any DNS provider —
  plus the VPS and one more moving part. Strictly worse than A unless CF
  is off the table.

So "which records must you be able to set" reduces to: **nameserver
control at the registrar** (A), **plain A/AAAA record control** (C, D), or
**nothing at all** (B).

## What NOT to bother with

- **DuckDNS / afraid.org FreeDNS / No-IP / Dynu** — no NS delegation for the
  shared subdomain; that is the wall regardless of PSL status.
  (afraid.org *can*
  delegate custom domains you own — that lands you back at "buy a domain".)
- **afraid.org shared domains specifically** (mooo.com etc.): not on the
  PSL (open PR #79), so `you.mojo.com` isn't a registrable domain to
  Cloudflare.
- **dedyn.io**: was PSL-listed and CF-compatible, but stopped taking
  applications in 2024.
- **free.hr and similar free-DNS subdomains**: not on the PSL → same wall.
- **eu.cc / uk.cc / ec.cc / gu.cc / us.cc (Gname/TechEdge)**: free
  second-levels with a PSL inclusion request still pending; only free for
  year one. Revisit if the PSL PR merges.
- **nip.io / sslip.io style wildcard DNS** — resolves an IP embedded in
  the name; your IP is CGNAT-private, so meaningless here.
