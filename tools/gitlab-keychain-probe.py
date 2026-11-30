#!/usr/bin/env python3
r"""Probe macOS Keychain GitLab credentials against a GitLab instance's API.

Every user-keychain item whose service/server name matches --match (default:
"gitlab") is looked up with `security find-*-password -w` and tried as a
PRIVATE-TOKEN against <base>/api/v4/user. Valid tokens get
/api/v4/personal_access_tokens/self (name, scopes, expiry) plus an admin
check via /api/v4/application/settings. Secrets are masked in the output —
full values are never printed.

Only probe credentials issued FOR the target instance: a PAT is valid on
exactly one GitLab, and every matched secret is transmitted to <base_url>
as a PRIVATE-TOKEN header — pointing the tool at a foreign instance ships
those credentials to its operator.

Keychain notes:
- genp items are matched by service name, inet (internet password) items by
  server name (+ protocol/port/path when set); both by account.
- Items created by other apps may pop a Keychain authorization dialog on
  first access — click "Always Allow" to keep runs unattended.
- `security dump-keychain` is used for enumeration only (attributes, no
  secrets) and can take several seconds on a large keychain.
- Items sharing service+account across keychains collapse to one row:
  `security find-*` resolves via the search list and cannot address a
  specific keychain, so the first match in search order is what gets
  probed — same semantics as the lookup itself.

VPN/DNS caveat: if the instance's DNS returns a bogus address (e.g. a
fake-ip VPN), pin the real one with --resolve HOST:PORT:IP (repeatable);
find it via `dig @8.8.8.8 <host>` or your split-DNS resolver.

TLS note: probes use curl's default trust store. For an instance with a
private CA, point CURL_CA_BUNDLE (or SSL_CERT_FILE) at the CA bundle in
the environment — `security`-level trust is not consulted, and env-var
support depends on the curl build's TLS backend.

Usage:
  gitlab-keychain-probe.py https://gitlab.example.com
  gitlab-keychain-probe.py http://192.168.1.20:8081 --match 'pac-audit|192\.168\.1\.20'
  gitlab-keychain-probe.py https://gitlab.example.com --list-only
"""

import argparse
import json
import re
import subprocess
import sys
import time

SECURITY_TIMEOUT = 30
ATTEMPTS = 3


def run(cmd, **kw):
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("errors", "replace")
    return subprocess.run(cmd, **kw)


def user_keychains():
    """User-domain keychains from the search list, in search order."""
    p = run(["security", "list-keychains"], timeout=30)
    if p.returncode != 0:
        sys.exit(f"security list-keychains failed: {p.stderr.strip()}")
    out = []
    for line in p.stdout.splitlines():
        kc = line.strip().strip('"')
        if kc and not kc.startswith("/Library/Keychains/") and kc not in out:
            out.append(kc)
    return out


def keychain_items():
    """Yield (kind, key, account, aux) for genp/inet items in user keychains.

    aux is (protocol, port, path) for inet items — the attributes
    find-internet-password needs to disambiguate items that share
    server+account — and None for genp items.
    """
    kind = key = acct = proto = port = path = None
    for kc in user_keychains():
        p = run(["security", "dump-keychain", kc], timeout=180)
        if p.returncode != 0:
            sys.exit(f"security dump-keychain {kc} failed: {p.stderr.strip()}")
        for line in p.stdout.splitlines():
            if line.startswith("keychain:"):
                if kind in ("genp", "inet") and key and acct:
                    yield kind, key, acct, (
                        (proto, port, path) if kind == "inet" else None)
                kind = key = acct = proto = port = path = None
            elif line.startswith("class:"):
                m = re.search(r'"(\w+)"', line)
                kind = m.group(1) if m else None
            else:
                m = re.match(r'\s*"(acct|svce|srvr|path)"<blob>="(.*)"\s*$', line)
                if m:
                    name, val = m.groups()
                    if name == "acct":
                        acct = val
                    elif kind == "genp" and name == "svce":
                        key = val
                    elif kind == "inet" and name == "srvr":
                        key = val
                    elif kind == "inet" and name == "path":
                        path = val
                elif kind == "inet":
                    m = re.match(r'\s*"port"<uint32>=0x([0-9A-Fa-f]+)', line)
                    if m:
                        port = int(m.group(1), 16)
                    else:
                        m = re.match(r'\s*"ptcl"<uint32>="([^"]+)"', line)
                        if m:
                            proto = m.group(1)
        if kind in ("genp", "inet") and key and acct:
            yield kind, key, acct, (
                (proto, port, path) if kind == "inet" else None)
            kind = key = acct = proto = port = path = None


def fetch_secret(kind, key, acct, aux):
    tool = "find-generic-password" if kind == "genp" else "find-internet-password"
    cmd = ["security", tool, "-s", key, "-a", acct]
    if aux:
        proto, port, path = aux
        if proto:
            cmd += ["-r", proto]
        if port:
            cmd += ["-P", str(port)]
        if path:
            cmd += ["-p", path]
    cmd.append("-w")
    try:
        p = run(cmd, timeout=SECURITY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"timeout after {SECURITY_TIMEOUT}s (keychain prompt?)"
    if p.returncode != 0:
        return None, (p.stderr.strip() or f"exit {p.returncode}")
    return p.stdout.strip(), None


def api_get(base, path, token, resolves, timeout):
    """GET <base><path> with PRIVATE-TOKEN via curl -K - (token stays off argv)."""
    if any(c in token for c in '"\n\r'):
        return "000", "secret contains a curl-config metacharacter"
    cmd = ["curl", "-q", "-sS", "-K", "-", "-m", str(timeout),
           "-w", "\n%{http_code}"]
    for r in resolves:
        cmd += ["--resolve", r]
    cmd.append(base.rstrip("/") + path)
    cfg = f'header = "PRIVATE-TOKEN: {token}"\n'
    last = "no response"
    for _ in range(ATTEMPTS):
        try:
            p = run(cmd, input=cfg, timeout=timeout + 15)
        except subprocess.TimeoutExpired:
            last = "curl killed by outer timeout"
            continue
        body, _, code = p.stdout.rpartition("\n")
        code = code.strip()
        if code != "000":
            return code, body
        last = p.stderr.strip() or "transport error"
        time.sleep(1)
    return "000", last


def mask(secret):
    n = len(secret)
    show = 8 if n > 12 else n // 2
    return f"{secret[:show]}…(len {n})"


def probe(base, kind, key, acct, secret, resolves, timeout):
    label = f"[{kind} {key} / {acct}]"
    masked = mask(secret)
    if not secret.startswith("glpat-"):
        masked += " (not glpat- format)"
    code, body = api_get(base, "/api/v4/user", secret, resolves, timeout)
    if code != "200":
        snippet = re.sub(r"\s+", " ", body).strip()[:100]
        if "revoked" in body.lower():
            return f"{label} {masked} STALE — token revoked/invalid: {snippet}"
        return f"{label} {masked} http={code} {snippet}"

    try:
        u = json.loads(body)
    except ValueError:
        u = None
    if not isinstance(u, dict) or "username" not in u:
        return (f"{label} {masked} http=200 but not a GitLab user response"
                f" — target may not be a GitLab API")
    user = f"{u.get('username')} ({u.get('name')})"

    code2, body2 = api_get(base, "/api/v4/personal_access_tokens/self",
                           secret, resolves, timeout)
    if code2 == "200":
        try:
            d = json.loads(body2)
            pat = (f" pat={d.get('name')!r}"
                   f" scopes={','.join(d.get('scopes') or [])}"
                   f" exp={d.get('expires_at')} active={d.get('active')}")
        except ValueError:
            pat = " pat-info unparsable"
    else:
        pat = f" pat-info http={code2}"

    code3, _ = api_get(base, "/api/v4/application/settings",
                       secret, resolves, timeout)
    admin = "yes" if code3 == "200" else ("denied" if code3 == "403"
                                         else f"unknown(http={code3})")
    return f"{label} {masked} VALID user={user}{pat} | admin={admin}"


def main():
    ap = argparse.ArgumentParser(
        description="Probe Keychain-stored GitLab tokens against an instance API.")
    ap.add_argument("base_url",
                    help="instance base URL, e.g. https://gitlab.example.com "
                         "or http://192.168.1.20:8081")
    ap.add_argument("--match", default="gitlab",
                    help="regex for keychain service/server names (default: gitlab)")
    ap.add_argument("--resolve", action="append", default=[],
                    metavar="HOST:PORT:IP",
                    help="pin DNS for the instance (repeatable; curl --resolve)")
    ap.add_argument("--list-only", action="store_true",
                    help="list matching keychain items; no secrets read, no probing")
    ap.add_argument("--timeout", type=int, default=15,
                    help="per-request curl timeout in seconds (default: 15)")
    args = ap.parse_args()

    try:
        rx = re.compile(args.match)
    except re.error as e:
        ap.error(f"bad --match regex: {e}")

    items, seen = [], set()
    for kind, key, acct, aux in keychain_items():
        if rx.search(key) and (kind, key, acct, aux) not in seen:
            seen.add((kind, key, acct, aux))
            items.append((kind, key, acct, aux))
    items.sort(key=lambda t: (t[1], t[2]))

    print(f"target: {args.base_url}", flush=True)
    print(f"keychain items matching /{args.match}/: {len(items)}", flush=True)
    if args.list_only:
        for kind, key, acct, aux in items:
            suffix = f" aux={aux}" if aux else ""
            print(f"  {kind} {key} / {acct}{suffix}", flush=True)
        return

    if not args.base_url.lower().startswith("https://"):
        print("warning: non-TLS target — secrets are sent without encryption",
              file=sys.stderr, flush=True)
    print(f"probing {args.base_url} with {len(items)} keychain secret(s); "
          "each is transmitted as a PRIVATE-TOKEN header",
          file=sys.stderr, flush=True)

    for kind, key, acct, aux in items:
        label = f"[{kind} {key} / {acct}]"
        try:
            secret, err = fetch_secret(kind, key, acct, aux)
            if secret is None:
                print(f"{label} unreadable: {err}", flush=True)
                continue
            if not secret:
                print(f"{label} empty secret — skipped", flush=True)
                continue
            print(probe(args.base_url, kind, key, acct, secret,
                       args.resolve, args.timeout), flush=True)
        except Exception as e:  # noqa: BLE001 — one bad item must not stop the sweep
            print(f"{label} error: {e}", flush=True)


if __name__ == "__main__":
    main()
