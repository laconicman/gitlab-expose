# Container registry

What the GitLab container registry is, the two ways to expose it, and how CI jobs use it. Placeholders: `<domain>` is a domain you own, `<node>.<tailnet>.ts.net` is the Tailscale name of the GitLab host.

## What it is, in plain terms

- A **container image** is a packed file system: an operating system userland plus the tools a CI job needs. A job runs inside a container started from such an image.
- A **registry** is a file server for images. `push` uploads an image under a name, `pull` downloads it. The name is an address: `<registry host>[:port]/<group>/<project>/<image>:<tag>`.
- GitLab ships a registry inside the omnibus package. It is a second web service next to the GitLab site, with its own URL. GitLab adds two things on top: each project gets its own image namespace (visible under **Deploy → Container registry**), and access follows the project's permissions.
- Without a registry, a runner can only use images from public registries or images that already lie in the runner machine's local image store.

The canonical setup, used by most self-hosted instances: one project holds the recipes of the CI images (`Containerfile`s), its pipeline builds them and pushes them to the instance's registry, and every other project's jobs name those images in `image:`.

## Enabling it

In `gitlab.rb`, with TLS terminated in front of the container as for the main site:

```ruby
registry['enable'] = true
registry_external_url 'https://<registry address>'      # what clients type; see the two paths
registry_nginx['listen_port'] = 5050                     # plain HTTP inside the container
registry_nginx['listen_https'] = false
registry_nginx['proxy_set_headers'] = { "X-Forwarded-Proto" => "https", "X-Forwarded-Ssl" => "on" }
```

Then publish container port 5050 on the host's loopback (`127.0.0.1:5050:5050`), restart the container (the omnibus image reconfigures on start; GitLab is down for several minutes), and route the registry address to `127.0.0.1:5050` on the TLS terminator.

`registry_external_url` is baked into every image name and into the upload URLs the registry hands out, so it must be exactly the address clients reach. Check before routing: `curl -i http://127.0.0.1:5050/v2/` answers `401` with `Www-Authenticate: Bearer realm="https://<gitlab>/jwt/auth"`. A push straight to the loopback port fails ("server gave HTTP response to HTTPS client"): the registry redirects uploads to the external HTTPS address. That is expected and shows the forwarded-protocol headers work.

## Two paths for the address

| | Own domain (the mature path) | Tailscale only |
|---|---|---|
| Address | `https://registry.<domain>` — a subdomain | `https://<node>.<tailnet>.ts.net:8443` — the same host name, another port |
| Why this shape | A subdomain is one more DNS record and certificate; nothing else changes | Tailscale issues a certificate for the node name only. A subdomain of it gets no certificate, so the registry takes a port instead |
| TLS terminator | Reverse proxy or tunnel: a second route `registry.<domain>` → `127.0.0.1:5050` (Cloudflare Tunnel: a second ingress rule plus a DNS route) | `sudo tailscale serve --bg --https=8443 http://127.0.0.1:5050` |
| Who can reach it | Whoever can reach the domain | Tailnet members only. Do not turn Funnel on for this port unless images must be public |
| Limits | Cloudflare's free plan caps a request body at about 100 MB; image layers above that fail to push | None from the transport |
| Image name | `registry.<domain>/<group>/<project>/<image>:<tag>` | `<node>.<tailnet>.ts.net:8443/<group>/<project>/<image>:<tag>` |

The GitLab side is identical in both; only `registry_external_url` and the route differ. Moving from one path to the other changes every image name, so jobs that pin images by name must be updated; images are pushed again under the new name.

`tailscale serve` needs root once: either run it with `sudo`, or allow a user with `sudo tailscale set --operator=<user>`.

## How jobs use it

- **Pull in `image:`**. The runner pulls with the job's own token (`CI_JOB_TOKEN`); no stored credential. The job's project must be on the image project's job-token allowlist (**Settings → CI/CD → Job token permissions**), and the user who started the pipeline must be able to read the image project. Both conditions apply: a pipeline started by a bot account fails with `403` until the bot is a member (Reporter is enough) of the image project, even when the allowlist is right.
- **Push from a job**. `printf %s "$CI_REGISTRY_PASSWORD" | podman login -u "$CI_REGISTRY_USER" --password-stdin "$CI_REGISTRY"`, then push to `$CI_REGISTRY_IMAGE/...`. The password goes through stdin, not `-p`: an argument is readable by other processes on the runner machine while the job runs. These variables exist only when the registry is enabled.
- **Push by hand**. Log in with a personal access token that has `write_registry` (or `api`).
- **Pin by digest** where the image identity matters: `image: <name>@sha256:<digest>`. A tag can be moved; a digest cannot.
- The job-token allowlist API on CE accepts projects (`target_project_id`); group entries may be unavailable, so list the consuming projects one by one.

## Without a registry

If every runner runs on the machine that built the image, `pull_policy = "if-not-present"` lets jobs use an image from the local store (`localhost/<name>:<tag>`) with no instance change. It is a valid first step and not a distribution method: a second runner machine, a rebuilt host, or a reviewer who wants to pull the exact image all need the registry.
