# GitLab feeds → desktop notifications

GitLab serves Atom feeds for activity, groups, projects and work-item lists,
plus iCal feeds for due dates. This page covers the feed URL scheme, the feed
token, and `tools/gitlab-feed-notify.py` — a small poller that turns new feed
entries into macOS notifications, no reader app required.

## Feed URLs

Pattern: `https://<host>/<path>.atom?feed_token=<token>`

| What | URL path |
|---|---|
| Your activity — everything you can see, incl. private projects | `/<username>.atom` |
| Group activity | `/<group>.atom`, nested groups `/<parent>/<subgroup>.atom` |
| Project activity — pushes, issues + comments, MRs | `/<namespace>/<project>.atom` |
| Work-item lists | `/<namespace>/<project>/-/issues.atom`, `/-/merge_requests.atom`, `/-/work_items.atom` |
| Due dates → calendar | `/<namespace>/<project>/-/issues.ics?feed_token=<token>` |

There is **no instance-wide feed** — "all events" means one subscription per
group or project. Group feeds already aggregate everything you can see in
that group. Feed events older than 3 years are purged server-side.

## Feed token

Avatar → **Edit profile** → **Access** → **Personal access tokens** →
**Feed token** → copy or *reset this token*. The master `glft-…` token works
on **any** feed URL; the subscribe buttons in the web UI mint per-path tokens
(`glft-…-<userid>`) valid for that one feed only. The `glft-` format dates
from GitLab 16.2.

The token is a **bearer secret**: anyone holding a feed URL reads those feeds
as you, including confidential issues. Keep URLs out of chats and repos;
reset the token in profile settings if it leaks. The token never expires and
survives password changes.

## `tools/gitlab-feed-notify.py`

Polls the feeds and posts one macOS notification per new entry (dedup by
entry id in `~/.local/state/gitlab-feed-notify/seen`). Python 3 stdlib only.

```bash
# one-off check (prints, notifies nothing new after first seed)
python3 tools/gitlab-feed-notify.py --dry-run \
  'https://<host>/<group>.atom?feed_token=glft-…'

# install: creates ~/.config/gitlab-feed-notify/feeds with a commented
# example, and a LaunchAgent polling every 5 minutes
python3 tools/gitlab-feed-notify.py --install-launchd
# then edit ~/.config/gitlab-feed-notify/feeds — one URL per line, '#' comments

python3 tools/gitlab-feed-notify.py --uninstall-launchd
```

Behaviour notes:

- **First run seeds silently** — existing entries are marked seen without
  notifying. `--all` notifies on all current entries, including on the first
  run; `--sound` plays the Glass sound; `--dry-run` prints `[new]` lines
  without notifying or saving state.
- Feed errors are reported per-feed and don't stop the others; the run exits
  non-zero if any feed failed. `http://` feed URLs are skipped unless
  `--allow-http` is passed (the token would travel cleartext) — prefer https
  or a tailnet address. State, config and log files are created owner-only
  (0700/0600). Log: `~/.local/state/gitlab-feed-notify/`.
- If the same event appears in two subscribed feeds (e.g. group + project),
  it notifies once — dedup is by entry id, not per feed.

## Alternatives

- **Feed reader:** NetNewsWire (free, native, iCloud syncs Mac↔iOS) or
  Reeder — better if you want to browse history, not just be pinged.
- **Calendar:** subscribe macOS/iOS Calendar to a project's
  `/-/issues.ics?feed_token=…` URL for issue due dates.
- **GitLab native:** email notifications + the Todo list
  (`/-/dashboard/todos`) already cover assignments, mentions and review
  requests — the feed poller is for ambient awareness, not a replacement.
