# Administering users

Sign-up is off (`signup_enabled: false`), so every account is made by an
administrator. This page is the set of operations a small invite-only
instance needed in practice, through the REST API so they can be repeated
and scripted. The same can be done by hand in **Admin → Users**.

**Evidence.** Unless tagged, a statement was observed on GitLab CE 19.6.2
(self-managed, no licence). *(docs)* means taken from the GitLab
documentation, *(source)* from reading GitLab's code; neither was tried
here.

## Setup

An administrator's personal access token with the `api` scope, kept in the
operating system's secret store and read into a variable — never pasted
into a command or a file. On macOS:

```bash
GL=https://<node>.<tailnet>.ts.net/api/v4     # or https://git.<domain>/api/v4
TOKEN=$(security find-generic-password -s <instance>-gitlab-<admin> -w)
api() { curl -sS --fail-with-body \
  -K <(printf 'header = "PRIVATE-TOKEN: %s"\n' "$TOKEN") "$@"; }
```

- Use an HTTPS address. The token is sent with every call, and over plain
  HTTP on a LAN anyone on the path can read it.
- The token and the passwords below reach curl through `<(printf …)`, a
  shell builtin, so they never appear in a process's arguments, where
  other local processes could read them. Works in bash and zsh.
- A rejected call prints curl's error and GitLab's `message`, and `api`
  exits non-zero. The examples keep `message` in their `jq` filter for
  that reason: an `id` of `null` means nothing was created.

Where an operation needs GitLab's Rails runner, `<exec>` below stands for
`podman exec` on the Podman route and `sudo docker exec` on the Docker
route. The runner takes about a minute to start.

On the Docker route `sudo` may have to ask for its password, which it
cannot do when the command arrives over `ssh` with something else on
standard input. Log in first (`ssh <ssh-alias>`) and run the part after
the alias on the host: `sudo` prompts on the terminal and the runner still
reads standard input *(reasoned; only the Podman form was run)*.

## Create a user

```bash
PASS=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24)
api -X POST "$GL/users" \
  --data-urlencode "username=<user>" --data-urlencode "name=<Full Name>" \
  --data-urlencode "email=<user>@<mail-domain>" \
  --data-urlencode "password@"<(printf %s "$PASS") \
  -d skip_confirmation=true | jq '{id,state,message}'
```

- A password given at creation is **not** flagged as expired: the account
  works at once over git and through the API.
- `skip_confirmation=true` matters on an instance without outgoing mail;
  without it the account waits for a confirmation message that never
  arrives *(docs)*. For the same reason the address may be a placeholder,
  but it must be unique.
- With working mail, `reset_password=true` instead of `password` sends the
  user a link to choose their own *(docs)*.
- Note the `id`; the calls below take it as `<id>`. To find it later:
  `api "$GL/users?username=<user>" | jq '.[0].id'`.

## Reset a password — and the expiry trap

```bash
PASS=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24)
api -X PUT "$GL/users/<id>" \
  --data-urlencode "password@"<(printf %s "$PASS") | jq '{id,message}'
```

A password that an administrator sets **for someone else** is flagged as
expired the moment it is set. Until that user signs in through the browser
and chooses a new one:

- every API call with their token answers
  `403 Forbidden - Your password expired. Please access GitLab from a web
  browser to update your password.`;
- git over HTTP is refused with the generic `HTTP Basic: Access denied`,
  for the password and for a token alike;
- git over SSH is refused as well *(source: both go through the same
  `access_git` check)*.

It looks like a broken account and is not. Three things to know:

- The API has no parameter that avoids it *(source: `lib/api/users.rb`
  sets `password_expires_at` whenever the caller is not the user)*.
- The flag cannot be read back: `GET /users/<id>` does not include
  `password_expires_at`, even for an administrator.
- Service accounts are exempt *(source)*.

That is the intended flow when the user can reach the browser: hand over
the temporary password, they replace it. When the password has to be
final — an account used only by scripts, or a user who was promised "this
is your password" — clear the flag with the Rails runner:

```bash
ssh <ssh-alias> '<exec> -i gitlab gitlab-rails runner -' <<'RUBY'
u = User.find_by_username('<user>')
u.update_column(:password_expires_at, nil)
puts "expired: #{u.reload.password_expired?}"
RUBY
```

To check a password against the instance without putting it on a command
line, pass it on standard input (prints `true` or `false`):

```bash
printf '%s\n' "$PASS" | ssh <ssh-alias> \
  "<exec> -i gitlab gitlab-rails runner \
   'puts User.find_by_username(\"<user>\").valid_password?(STDIN.gets.chomp)'"
```

## Roles

A user sees nothing private until added to a group or project. Access
levels *(numbers from the docs; 20 to 50 used here)*:

| Level | Role | In short |
|---|---|---|
| 10 | Guest | issues only, no code |
| 20 | Reporter | read code, pipelines and packages |
| 30 | Developer | push branches, open merge requests, run pipelines |
| 40 | Maintainer | merge to protected branches, change project settings |
| 50 | Owner | manage members, delete the group or project |

```bash
api -X POST "$GL/groups/<group-id>/members" -d user_id=<id> -d access_level=30
api -X PUT  "$GL/groups/<group-id>/members/<id>" -d access_level=40   # change
api -X DELETE "$GL/groups/<group-id>/members/<id>"                    # remove
api "$GL/users/<id>/memberships" | jq -c '.[]'                        # check
```

- Projects take the same calls under `/projects/<project-id>/members`.
- A group role is inherited by everything inside the group. A project can
  raise it for one person but not lower it: the attempt answers
  `should be greater than or equal to Maintainer inherited membership from
  group …`. To give someone less in one project, give them less in the
  group and raise it elsewhere.
- Give roles on groups, not on single projects, unless the exception is
  the point; it is the arrangement that stays readable.

## Tokens for another user

```bash
api -X POST "$GL/users/<id>/personal_access_tokens" \
  -d name=<purpose> -d 'scopes[]=api' -d expires_at=<YYYY-MM-DD> | jq -r .token
```

- The token value is shown in this answer and never again; store it
  straight away.
- Without `expires_at` the token expires one year out (the instance
  requires an expiry: `require_personal_access_token_expiry: true`).
- A token made this way is an ordinary one: the user sees it in their
  profile and can revoke it *(source)*.
- An **impersonation token** — the same call on
  `/users/<id>/impersonation_tokens` — acts as the user but is not shown
  in their profile *(source)*; only administrators can list or revoke it.
  Prefer an ordinary token for anything the user should know about, and a
  service account over impersonating a person.
- List and revoke:

```bash
api "$GL/personal_access_tokens?user_id=<id>" | jq -c '.[] | {id,name,active}'
api -X DELETE "$GL/personal_access_tokens/<token-id>"   # the token then gets 401
```

## Service accounts

An account for automation that is nobody's: it owns tokens and triggers,
and its name is what pipelines and audit trails show.

```bash
api -X POST "$GL/service_accounts" -d name="<Name>" -d username=<name>-bot
```

- Works on a self-managed instance without a licence; the Free tier has
  had it since GitLab 18.11 *(docs)*.
- The account is created external with a generated `noreply` address and
  no password: it cannot sign in *(source: policy prevents `log_in`)* and
  acts only through tokens, made as in the section above.
- [External](https://docs.gitlab.com/administration/external_users/)
  means it sees only public content and what it is added to *(docs)*,
  so add it explicitly, with the lowest role that does the job.

## Suspend or remove

```bash
api -X POST "$GL/users/<id>/block"     # reversible: /unblock
api -X DELETE "$GL/users/<id>"         # permanent
```

- **Block** first when in doubt. A blocked user is refused by git, and
  cannot sign in *(docs)*; memberships and authorship are kept *(docs)*.
- **Delete** answers `204` at once but runs in the background: the user
  shows as `blocked` for a few minutes, then is gone. Their issues, merge
  requests and comments are kept and reassigned to a "Ghost User"
  *(source)*.
- `?hard_delete=true` destroys those contributions too, along with groups
  the user was the only owner of *(source)*. It is rarely what is wanted
  for a person; it is right for a throwaway test account.

## Where the credentials go

One item per secret in the administrator's keychain, named so that the kind
is obvious: `<instance>-gitlab-<user>` for a token, `…-<user>-pass` for a
password, with a comment saying what it is.

```bash
security add-generic-password -U -s <instance>-gitlab-<user>-pass -a <user> \
  -j "account password, not a token" -w "$PASS"
security find-generic-password -s <instance>-gitlab-<user>-pass -w   # read
```

`security` takes the secret as an argument, so it is briefly visible to
other processes on that machine; end the command with a bare `-w` instead
to be prompted for it *(docs)*.

A password opens the browser and git over HTTP; only a token opens the
API. Hand a new user their password over a channel other than the one
that carries the address of the instance.

## Checks

```bash
api "$GL/application/settings" | jq .signup_enabled         # false
api "$GL/users?username=<user>" | jq '.[0] | {id,state}'    # active
api "$GL/users/<id>/memberships" | jq -c '.[]'              # roles as intended
api "$GL/groups/<group-id>/members/all" | jq -r '.[] | "\(.username) \(.access_level)"'
```

`members/all` includes inherited members, which the plain `members` call
leaves out *(docs)*.

## References

- [Users API](https://docs.gitlab.com/api/users/),
  [user tokens](https://docs.gitlab.com/api/user_tokens/),
  [personal access tokens](https://docs.gitlab.com/api/personal_access_tokens/)
- Members API for [groups](https://docs.gitlab.com/api/group_members/) and
  [projects](https://docs.gitlab.com/api/project_members/),
  [roles and permissions](https://docs.gitlab.com/user/permissions/)
- [Service accounts API](https://docs.gitlab.com/api/service_accounts/)
- [Moderate users](https://docs.gitlab.com/administration/moderate_users/)
  (block, ban, deactivate),
  [what deletion keeps](https://docs.gitlab.com/user/profile/account/delete_account/#associated-records)
