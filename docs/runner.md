# CI runner on the same host

GitLab stores pipelines; it does not run them. A job stays `pending`
("this job is stuck because the project doesn't have any runners online")
until a **runner** — a separate process that polls GitLab for jobs and
executes them — is registered. The compose file here starts no runner, so
CI does nothing until you add one. [GitLab Runner docs](https://docs.gitlab.com/runner/).

This page sets one up on the GitLab host itself: an unprivileged user
service that runs each job in a fresh container. Files: `runner/`.

## What gets installed

```
gitlab-runner (systemd user service, plain binary)
      │ polls  https://<gitlab-url>/api/v4   (outbound only)
      │ per job: container API on a local socket
container engine  ──>  job container (image from the job's `image:`)
                           │ git clone https://<gitlab-url>/<group>/<repo>.git
```

- **Executor `docker`**: a new container per job, nothing persists between
  jobs. With Podman the same executor talks to Podman's Docker-compatible
  socket. [Docker executor](https://docs.gitlab.com/runner/executors/docker/),
  [Use Podman to run Docker commands](https://docs.gitlab.com/runner/executors/docker/#use-podman-to-run-docker-commands).
- **Scope**: register the runner for one group (or one project), not the
  instance, so only that group's pipelines can run code on the host.
  [Manage runners](https://docs.gitlab.com/ci/runners/runners_scope/).
- **No inbound port**: the runner only makes outbound requests.

## Alternatives, briefly

| Choice | Why not here |
|---|---|
| `shell` executor | Jobs run as the runner's user directly on the host: no isolation, state leaks between jobs, and the host's tools become part of every result. [Shell executor](https://docs.gitlab.com/runner/executors/shell/) |
| Runner itself in a container | Works ([docs](https://docs.gitlab.com/runner/install/docker/)), but the runner then needs the engine socket mounted in, and paths it hands to the engine must mean the same thing on both sides. A plain binary shares the host's view and avoids that. |
| Runner on another machine | The right answer once the GitLab host is short of RAM or jobs are heavy; nothing below changes except where the service runs. |
| Rootful Docker socket | Simple, but anyone who can start a job can become root on the host through the socket. Rootless Podman (or rootless Docker) bounds a job to an unprivileged user. [Security for self-managed runners](https://docs.gitlab.com/runner/security/) |
| Kubernetes executor | Needs a cluster. |

## Install (rootless Podman)

Prerequisite: Podman itself. `scripts/setup.sh` installs Docker, not Podman,
so on that baseline install it once (`sudo apt-get install -y podman`).
Everything after that runs without root.

On `<host>`, as the unprivileged user that will own the runner:

```bash
# 1. binary — pin a version whose major.minor matches the GitLab server, verify it
V=19.6.0
B=https://gitlab-runner-downloads.s3.amazonaws.com/v$V
mkdir -p ~/.local/bin ~/gitlab-runner
curl -fsSL -o ~/.local/bin/gitlab-runner $B/binaries/gitlab-runner-linux-amd64
curl -fsSL $B/release.sha256 | grep 'binaries/gitlab-runner-linux-amd64$'
sha256sum ~/.local/bin/gitlab-runner          # must equal the line above
chmod 755 ~/.local/bin/gitlab-runner

# 2. Podman's Docker-compatible socket for this user
systemctl --user enable --now podman.socket   # /run/user/$(id -u)/podman/podman.sock
loginctl show-user "$USER" -p Linger          # must be yes; else: sudo loginctl enable-linger $USER
```

Create the runner in GitLab — Group → Build → Runners → **Create group
runner**, or by API ([Create a runner linked to a user](https://docs.gitlab.com/api/users/#create-a-runner-linked-to-a-user)):

```bash
curl -s -H "PRIVATE-TOKEN: $TOK" -X POST "https://<gitlab-url>/api/v4/user/runners" \
  -d runner_type=group_type -d group_id=<id> -d description=<host>-podman \
  -d run_untagged=true -d locked=true -d tag_list=podman
# → {"id":…, "token":"glrt-…"}   shown once
```

The `glrt-` value is the runner's **authentication token**: it goes into
`config.toml` and nowhere else. (Registration tokens, the older flow, are
deprecated — [Registering runners](https://docs.gitlab.com/runner/register/).)

```bash
install -m 600 runner/config.toml.example ~/gitlab-runner/config.toml   # then edit: url, token, uid
install -D -m 644 runner/gitlab-runner.service ~/.config/systemd/user/gitlab-runner.service
systemctl --user daemon-reload
systemctl --user enable --now gitlab-runner.service
~/.local/bin/gitlab-runner verify --config ~/gitlab-runner/config.toml   # "is valid"
```

To use the Docker daemon instead, keep the unit a **user** unit (its `%h`
paths resolve to `/root` in a system unit) and point both
`Environment=DOCKER_HOST=` in the unit and `host =` in `config.toml` at
`unix:///var/run/docker.sock`; the user must be in the `docker` group, which
is root-equivalent — the trade-off from the table above.

## Which URL the runner uses

`url` in `config.toml` is used twice: the runner polls its API, and — unless
`clone_url` overrides it — job containers clone from it. So it must be
reachable **from inside a job container**, not merely from the host.

| Candidate | From a job container | Notes |
|---|---|---|
| Public name (`https://git.<domain>`, or `https://<node>.<tailnet>.ts.net` with Funnel) | Works wherever outbound HTTPS works | Same name GitLab puts into every link and clone URL (`external_url`); valid TLS. Cost: traffic leaves the host and comes back through the tunnel or relay, and the 100 MB request cap of the Cloudflare free plan applies to artifact uploads. **Default choice.** |
| LAN address (`http://<lan-ip>:8081`) | Only if GitLab's HTTP port is published on the LAN, and then it depends on the container network — see below | The compose file here binds it to loopback (`127.0.0.1:8081:80`), so by default nothing listens on `<lan-ip>`; publishing it wider is a deliberate change. Plain HTTP; the API and git smart-HTTP answer there, but every link GitLab generates still uses `external_url`. Needs `clone_url = "http://<lan-ip>:8081"` as well, or clones still go to the public name. Worth it only when artifacts are large or the tunnel is slow. |
| `http://127.0.0.1:8081` | Never: loopback inside a container is the container | — |

[How `clone_url` works](https://docs.gitlab.com/runner/configuration/advanced-configuration/#how-clone_url-works).

Whether a rootless container can reach the host's own LAN address depends
on Podman's user-mode network helper:

- **pasta** (Podman 5 default) copies the host's addresses into the
  rootless network namespace, so a connection to `<lan-ip>` ends inside that
  namespace instead of on the host: refused. Podman maps
  `host.containers.internal` to a separate address for this reason.
  [podman-run `--network`](https://docs.podman.io/en/latest/markdown/podman-run.1.html#network-mode-net)
- **slirp4netns** puts the namespace behind its own NAT, and `<lan-ip>`
  reaches the host normally.

Measured on Ubuntu 26.04 / Podman 5.7.0: refused under pasta, open under
slirp4netns (bridge network, as jobs use).

Check before choosing, from a throwaway container on the bridge network
jobs use (`podman` is the name of Podman's default bridge):

```bash
podman run --rm --network podman docker.io/library/debian:12 \
  bash -c 'exec 3<>/dev/tcp/<lan-ip>/8081 && echo open || echo refused'
```

## Ubuntu 26.04: jobs fail with `kill network process: permission denied`

Symptom, in the job log or `journalctl --user -u gitlab-runner`:

```
rootless netns: kill network process: permission denied
```

Ubuntu 26.04's `passt` package ships an AppArmor profile for `pasta` that
does not let Podman send it SIGTERM, so tearing down a rootless **bridge**
network fails. The executor puts every job on a bridge network, so every
job is hit. Containers on the default per-container pasta network (the
GitLab container itself, if it runs under rootless Podman) are not: each
has its own pasta process that Podman never signals.
[LP#2154379](https://bugs.launchpad.net/bugs/2154379),
[LP#2174446](https://bugs.launchpad.net/bugs/2174446). Ubuntu 24.04 has no
such profile.

Two ways out:

- **With root** — add the missing rule to `/etc/apparmor.d/usr.bin.pasta`
  and reload (`sudo apparmor_parser -r /etc/apparmor.d/usr.bin.pasta`):

  ```
  signal (receive) set=(term) peer=podman,
  ```

- **Without root** — make slirp4netns the rootless helper, in
  `~/.config/containers/containers.conf`:

  ```toml
  [network]
  default_rootless_network_cmd = "slirp4netns"
  ```

  This is a per-user default: **every** rootless container of that user
  started afterwards uses it, including a GitLab container at its next
  restart. To keep one on pasta regardless, name the network explicitly
  (`Network=pasta` in a quadlet, `--network pasta` on the command line).
  slirp4netns is slower than pasta; remove the override once the profile
  is fixed.

## Verify

```bash
systemctl --user is-active gitlab-runner.service podman.socket   # active active
curl -s -H "PRIVATE-TOKEN: $TOK" "https://<gitlab-url>/api/v4/groups/<id>/runners"
#   → status "online", runner_type "group_type"
```

Then a one-job pipeline in any project of the group:

```yaml
smoke:
  script: [uname -a, id, echo ok]
```

The first lines of its log name the runner, the executor and the image.
`id` printing `uid=0` is root *inside* the container, mapped to the
unprivileged user outside.

## Operate

```bash
journalctl --user -u gitlab-runner.service -f
systemctl --user restart gitlab-runner.service
systemctl --user disable --now gitlab-runner.service      # stop for good
```

Remove: delete the runner in GitLab (UI, or `DELETE /api/v4/runners/<id>`),
then the `[[runners]]` block. `gitlab-runner unregister` does not delete
runners created with an authentication token.

Not covered here: `services:` containers, per-build networks
(`FF_NETWORK_PER_BUILD`), a shared cache, more than one concurrent job.
