# Labels and work items

Labels are the shared vocabulary for triage: `type::*` says what kind of
work it is, `status::*` where it stands, `priority::*`/`type::critical`
how urgent. When several people — or several instances — track the same
body of work, keeping one taxonomy everywhere is what makes a query like
"everything `type::feature` not yet done" answer the same question on
each instance.

This page covers listing, copying and applying labels through the REST
API, and the group/project scoping rules that decide where a label has
to be created to be usable. The `api()` helper and the token-handling
rules are in `users.md` → Setup; they apply here unchanged — a token
reaches curl through `-K <(printf …)`, never through `-H` in the
argument list where other local processes can read it. Observed on
GitLab CE 19.6.2 (self-managed, no licence); *(docs)* marks statements
taken from the GitLab documentation rather than tried here.

## Where labels live

A label belongs to exactly one scope, widest first:

- **Instance** — visible everywhere (`/api/v4/labels`; group and project
  endpoints only cover their own scopes).
- **Top-level group** — inherited by its subgroups and all their
  projects. This is where a taxonomy belongs: create it once and every
  project underneath can use it *(docs)*.
- **Subgroup / project** — only that subtree. Use for project-specific
  labels, not for the shared set.

`GET /groups/:id/labels` and `GET /projects/:id/labels` return the
labels **available** at that scope, including inherited ones — so a
project listing already shows the group taxonomy without duplicating
it *(reasoned from observed output; the endpoint returns the union)*.

## Copying a taxonomy between instances

The recipe used to mirror the `plc-kuprim` label set onto a second
instance: read the source, write the target, verify. Label fields go
through JSON end to end — TSV would mangle descriptions containing
newlines, tabs or backslashes.

```bash
set -euo pipefail   # a failed fetch must abort, not yield empty files

# 1. Read every page from the source instance. GitLab answers with
#    RFC 5988 Link headers; curl --paginate follows them, and jq -c
#    emits one JSON object per label across all pages.
SRC=https://git.<source-domain>/api/v4
SRC_TOKEN=$(security find-generic-password -s <source>-gitlab-<admin> -w)
curl -sS --fail-with-body --paginate \
  -K <(printf 'header = "PRIVATE-TOKEN: %s"\n' "$SRC_TOKEN") \
  "$SRC/groups/plc-kuprim/labels?per_page=100" \
  | jq -c '.[] | {name, color, description: (.description // "")}' \
  > labels.jsonl

# 2. Create each label on the target group (here: group id 6).
#    `|| echo` keeps one already-existing label from aborting the loop
#    under set -e; step 3 is the real check that everything landed.
while IFS= read -r l; do
  api -X POST "$GL/groups/6/labels" \
    -H 'Content-Type: application/json' --data "$l" \
    | jq -r '.name // .message' || echo "FAILED: $l"
done < labels.jsonl

# 3. Verify the target sees the same set (paginated, like step 1).
#    Both sides reduce to sorted compact JSON of {name,color,
#    description} — names alone would miss a pre-existing label whose
#    color or description differs from the source (GitLab keeps the
#    old values on a duplicate POST).
api --paginate "$GL/groups/6/labels?per_page=100" \
  | jq -sc 'add | map({name, color, description: (.description // "")})
            | sort_by(.name) | .[]' > target-labels.txt
jq -sc 'map({name, color, description: (.description // "")})
        | sort_by(.name) | .[]' labels.jsonl > source-labels.txt
diff source-labels.txt target-labels.txt && echo TAXONOMY-MATCH
```

- A group label needs `api` scope on both ends; project labels the same.
- Re-running step 2 on an existing label gets a `400` "Label already
  exists" — the loop prints it and continues; step 3 confirms the
  final state either way.
- `color` is a hex string (`#rrggbb`); `description` is optional but
  worth copying — it is what a newcomer reads in the label picker.

## Applying labels to a work item

Issues, tasks and epics are all work items; the REST surface is the
issues API (`/projects/:id/issues`), and the new UI shows them under
`/-/work_items/` *(docs)*. Labels go in the `labels` parameter as a
comma-separated string of **names** — the scope does not matter, any
label visible at the project resolves:

```bash
api -X POST "$GL/projects/<id>/issues" \
  --data-urlencode "title=<title>" \
  --data-urlencode "description@-" \
  -d "labels=type::feature" <<'EOF' | jq '{iid,web_url,labels}'
<body>
EOF

# or change later:
api -X PUT "$GL/projects/<id>/issues/<iid>" -d "labels=type::feature,status::doing"
```

- `PUT` **replaces** the whole label set, it does not add — resend every
  label the item should keep.
- A label name that does not resolve is silently dropped from the
  result rather than erroring *(reasoned)* — check the `labels` array
  in the response instead of trusting the request.

## References

- [Group labels API](https://docs.gitlab.com/api/group_labels/),
  [project labels API](https://docs.gitlab.com/api/project_labels/),
  [instance labels API](https://docs.gitlab.com/api/labels/)
- [Issues API](https://docs.gitlab.com/api/issues/) — work item
  creation and `labels` parameter
- [Label management](https://docs.gitlab.com/user/project/labels/) —
  scope inheritance rules
