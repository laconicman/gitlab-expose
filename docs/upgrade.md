# Upgrading GitLab

The official procedure is the reference — read the pages for the *target*
version before touching anything:

- [Before you upgrade](https://docs.gitlab.com/update/plan_your_upgrade/) —
  upgrade path, health checks, backup and rollback
- [Upgrade Docker instances](https://docs.gitlab.com/update/docker/) — the
  mechanics for a container install
- [Patch releases](https://docs.gitlab.com/releases/patches/) — security
  fixes ship as patch releases for every supported minor; critical ones are
  called out on the release notes

This page keeps only what is specific to this deployment and what drifts
too fast to cite there.

## Upgrade path

- You cannot skip a **required stop**: `x.2`, `x.5`, `x.8`, `x.11` of each
  major. Check [Plan your upgrade path](https://docs.gitlab.com/update/upgrade_paths/)
  before jumping minors — a stop means several upgrades, each with its own
  wait for background migrations.
- Take the **latest patch** of the target minor, never the `.0`.
- GitLab Runner's major.minor should match the server's — the same binary
  swap as install (`docs/runner.md`), only needed when the minor changes.

## Before the restart

1. **Background migrations finished.** They must all be done before *each*
   upgrade — unfinished ones are the usual cause of a failed upgrade.
   `podman exec gitlab gitlab-rake gitlab:background_migrations:status`
   prints one row per migration; an empty result means clear.
2. **Pause CI.** `systemctl --user stop gitlab-runner` — a job caught
   mid-flight loses its trace updates while GitLab is down (they mostly
   self-heal, but a stopped runner never starts one).
3. **Maintenance mode** (optional; shows a banner instead of errors):
   `podman exec -i gitlab gitlab-rails runner` then
   `ApplicationSetting.current.update!(maintenance_mode: true)`.
   `maintenance_mode` is read-only in `PUT /application/settings` — the
   API refuses it; the Rails runner is the way.
4. **Backup.** `podman exec gitlab gitlab-backup create` — the tarball
   lands in `/var/opt/gitlab/backups` (the `gitlab_data` volume, so it
   survives the upgrade). It does **not** include `gitlab.rb` or
   `gitlab-secrets.json`; copy both out first — without the secrets file a
   restore cannot decrypt tokens and CI variables.

## The upgrade itself (quadlet route)

The quadlet pins the image tag, so `podman pull` + restart alone keeps
running the old version — bump the tag first:

```bash
podman pull docker.io/gitlab/gitlab-ce:<new-tag>-ce.0
sed -i 's|gitlab-ce:<old>|gitlab-ce:<new>|' \
    ~/.config/containers/systemd/gitlab.container
systemctl --user daemon-reload
systemctl --user restart gitlab
```

First boot reconfigures and runs DB migrations — *measured* ~7 min on the
home host. Poll readiness from outside with
`curl http://<lan-ip>:8081/api/v4/version` — `/-/readiness` 404s through
the port forwarder (`docs/podman.md`); use the version endpoint. The front
door (Funnel/`tailscale serve`) needs no change — it fronts the published
port, not the container.

## After

- `/api/v4/version` shows the new version; `podman exec gitlab
  gitlab-ctl status` is all `run:`.
- New background migrations start — let them finish before the *next*
  upgrade (same check as above).
- `systemctl --user start gitlab-runner`; maintenance mode off with the
  same runner call, `update!(maintenance_mode: false)`.

## Rollback

The old image stays in `podman images` — point the quadlet tag back,
`daemon-reload`, restart. If the database already migrated past what the
old version understands, restore instead: `gitlab-backup restore
<timestamp>` must run on the **same** GitLab version as the backup, so
rollback then means old image plus restore, not just a tag flip.
