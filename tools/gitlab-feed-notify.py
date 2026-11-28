#!/usr/bin/env python3
"""Poll GitLab Atom feeds; post a macOS notification for each new entry.

Feed URLs look like https://<host>/<group-or-project>.atom?feed_token=glft-...
The token comes from GitLab → Edit profile → Access → Personal access tokens
→ Feed token. See docs/feeds.md in the gitlab-expose repo.

Seen entry ids are kept in ~/.local/state/gitlab-feed-notify/seen so each
entry notifies exactly once across runs. The first run only seeds the state —
use --all to be notified about everything currently in the feeds.
"""

import argparse
import html
import os
import plistlib
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

CONFIG_DIR = Path.home() / ".config" / "gitlab-feed-notify"
STATE_DIR = Path.home() / ".local" / "state" / "gitlab-feed-notify"
FEEDS_FILE = CONFIG_DIR / "feeds"
SEEN_FILE = STATE_DIR / "seen"
LOG_FILE = STATE_DIR / "notify.log"
LAUNCHD_LABEL = "local.gitlab-feed-notify"
POLL_SECONDS = 300
MAX_SEEN = 20000

FEEDS_FILE_EXAMPLE = """\
# One feed URL per line, '#' starts a comment.
# Get the feed_token: GitLab → avatar → Edit profile → Access →
# Personal access tokens → Feed token (glft-...). It works on any feed URL.
#
# https://<host>/<group>.atom?feed_token=glft-...
# https://<host>/<namespace>/<project>.atom?feed_token=glft-...
"""


def clean(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def feed_label(url):
    path = urlparse(url).path.strip("/")
    if path.endswith(".atom"):
        path = path[: -len(".atom")]
    return path or urlparse(url).netloc


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_http):
        self.allow_http = allow_http
        super().__init__()

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme == "http" and not self.allow_http:
            raise ValueError(
                f"redirect to cleartext {newurl.split('?', 1)[0]} blocked "
                "— pass --allow-http to permit"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_feed(url, allow_http=False):
    req = urllib.request.Request(url, headers={"User-Agent": "gitlab-feed-notify/1.0"})
    opener = urllib.request.build_opener(_RedirectGuard(allow_http))
    with opener.open(req, timeout=30) as resp:
        return resp.read()


def localname(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_entries(data):
    root = ET.fromstring(data)
    entries = []
    for entry in root.iter():
        if localname(entry.tag) != "entry":
            continue
        kids = {}
        for child in entry:
            kids.setdefault(localname(child.tag), []).append(child)

        def text(name):
            els = kids.get(name, [])
            return clean(els[0].text) if els else ""

        links = kids.get("link", [])
        link = ""
        for el in links:
            if el.get("rel", "alternate") == "alternate":
                link = el.get("href", "")
                break
        if not link and links:
            link = links[0].get("href", "")

        author = ""
        for a in kids.get("author", []):
            for n in a:
                if localname(n.tag) == "name":
                    author = clean(n.text)
                    break
            if author:
                break

        entries.append(
            {
                "id": text("id") or link or text("title"),
                "title": text("title"),
                "link": link,
                "author": author,
            }
        )
    return entries


def load_seen(path):
    if not path.exists():
        return [], set()
    lines = path.read_text().splitlines()
    return lines, set(lines)


def write_private(path, text, append=False):
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o600), "a" if append else "w") as fh:
        fh.write(text)


def save_seen(path, order):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent == STATE_DIR:
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    kept = order[-MAX_SEEN:]
    write_private(path, "\n".join(kept) + "\n")
    os.chmod(path, 0o600)


def as_quote(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def notify(title, message, sound=False):
    script = "display notification {} with title {}".format(
        as_quote(message), as_quote(title)
    )
    if sound:
        script += ' sound name "Glass"'
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"osascript failed: {result.stderr.strip()}", file=sys.stderr)
    return result.returncode == 0


def log_line(text):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(STATE_DIR, 0o700)
    except OSError:
        pass
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_private(LOG_FILE, f"{ts} {text}\n", append=True)
    os.chmod(LOG_FILE, 0o600)


def read_feeds_file(path):
    urls = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            urls.append(line)
    return urls


def install_launchd(feeds_file, state_file, sound, allow_http):
    feeds_file = feeds_file.resolve()
    feeds_file.parent.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(STATE_DIR, 0o700)
    if not feeds_file.exists():
        write_private(feeds_file, FEEDS_FILE_EXAMPLE)
        os.chmod(feeds_file, 0o600)
        print(f"created {feeds_file} — add your feed URLs there")

    agents_dir = Path.home() / "Library" / "LaunchAgents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    plist_path = agents_dir / f"{LAUNCHD_LABEL}.plist"
    plist_args = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--feeds-file",
        str(feeds_file),
    ]
    if state_file.resolve() != SEEN_FILE.resolve():
        plist_args += ["--state-file", str(state_file.resolve())]
    if sound:
        plist_args.append("--sound")
    if allow_http:
        plist_args.append("--allow-http")
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": plist_args,
        "StartInterval": POLL_SECONDS,
        "RunAtLoad": True,
        "StandardOutPath": str(STATE_DIR / "launchd.log"),
        "StandardErrorPath": str(STATE_DIR / "launchd.err.log"),
    }
    plist_path.write_bytes(plistlib.dumps(payload))
    domain = f"gui/{os.getuid()}"
    subprocess.run(
        ["launchctl", "bootout", f"{domain}/{LAUNCHD_LABEL}"], capture_output=True
    )
    result = subprocess.run(
        ["launchctl", "bootstrap", domain, str(plist_path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        sys.exit(1)
    print(
        f"installed {plist_path}: polls every {POLL_SECONDS}s, "
        f"logs to {STATE_DIR}/launchd.log"
    )


def uninstall_launchd():
    domain = f"gui/{os.getuid()}"
    subprocess.run(
        ["launchctl", "bootout", f"{domain}/{LAUNCHD_LABEL}"], capture_output=True
    )
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
    if plist_path.exists():
        plist_path.unlink()
    print(f"removed {LAUNCHD_LABEL}")


def main():
    parser = argparse.ArgumentParser(
        description="Poll GitLab Atom feeds and notify via macOS Notification Center."
    )
    parser.add_argument("urls", nargs="*", help="feed URLs (default: --feeds-file)")
    parser.add_argument("--feeds-file", type=Path, default=FEEDS_FILE)
    parser.add_argument("--state-file", type=Path, default=SEEN_FILE)
    parser.add_argument("--dry-run", action="store_true", help="print, don't notify or save")
    parser.add_argument("--all", action="store_true", help="notify on all current entries")
    parser.add_argument("--sound", action="store_true", help='play the "Glass" sound')
    parser.add_argument(
        "--allow-http",
        action="store_true",
        help="permit http:// feed URLs (feed_token travels cleartext)",
    )
    parser.add_argument("--install-launchd", action="store_true")
    parser.add_argument("--uninstall-launchd", action="store_true")
    args = parser.parse_args()

    if args.install_launchd:
        install_launchd(args.feeds_file, args.state_file, args.sound, args.allow_http)
        return
    if args.uninstall_launchd:
        uninstall_launchd()
        return

    urls = args.urls or (
        read_feeds_file(args.feeds_file) if args.feeds_file.exists() else []
    )
    if not urls:
        parser.error(
            f"no feed URLs — pass them as arguments or fill {args.feeds_file}"
        )

    first_run = not args.state_file.exists()
    order, seen = load_seen(args.state_file)
    failures = 0
    succeeded = 0

    for url in urls:
        try:
            label = feed_label(url)
            if urlparse(url).scheme == "http" and not args.allow_http:
                print(
                    f"[skip] {label}: http:// — pass --allow-http to send "
                    "the feed_token cleartext",
                    file=sys.stderr,
                )
                continue
            entries = parse_entries(fetch_feed(url, args.allow_http))
        except Exception as exc:  # noqa: BLE001 — report and continue with other feeds
            print(f"[feed error] {url.split('?', 1)[0]}: {exc}")
            failures += 1
            continue
        succeeded += 1

        if first_run and not (args.all or args.dry_run):
            print(f"[{label}] {len(entries)} entries — seeding state, no notifications")
            for e in entries:
                if e["id"] not in seen:
                    seen.add(e["id"])
                    order.append(e["id"])
            continue

        batch = set()
        fresh = []
        for e in entries:
            if e["id"] in batch:
                continue
            batch.add(e["id"])
            if args.all or e["id"] not in seen:
                fresh.append(e)

        for e in fresh:
            who = (
                f" ({e['author']})"
                if e["author"] and e["author"].lower() not in e["title"].lower()
                else ""
            )
            line = f"[{label}] {e['title']}{who} — {e['link']}"
            if args.dry_run:
                print(f"[new] {line}")
                continue
            if not notify(f"GitLab: {label}", e["title"] + who, sound=args.sound):
                print(f"[notify failed] {line}")
                failures += 1
                continue
            log_line(line)
            print(f"[notify] {line}")
            if e["id"] not in seen:
                order.append(e["id"])
            seen.add(e["id"])

    if not args.dry_run and (not first_run or succeeded > 0):
        save_seen(args.state_file, order)
    if failures or succeeded == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
