# Labels and work items

Labels are the shared vocabulary for triage: `type::*` says what kind of
work it is, `status::*` where it stands, `priority::*`/`type::critical`
how urgent. When several people — or several instances — track the same
body of work, keeping one taxonomy everywhere is what makes a query like
"everything `type::feature` not yet done" answer the same question on
each instance.

This page covers listing, copying and applying labels through the REST
API, and the group/project scoping rules that decide where a label has
to be created to be usable. Observed on GitLab CE 19.6.2 (self-managed,
no licence); *(docs)* marks statements taken from the GitLab
documentation rather than tried here.

## Where labels live

A label belongs to exactly one scope, widest first:

- **Instance** — visible everywhere (`/api/v4/namespaces/:id/labels`
  only covers groups/projects; instance labels go through
  `/api/v4/labels`).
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
instance: read the source, write the target, verify.

```bash
# 1. Read from the source instance (group id or url-encoded path)
curl -s -H "PRIVATE-TOKEN: $SRC_TOKEN" \
  "$SRC/api/v4/groups/plc-kuprim/labels?per_page=100" \
  | jq -r '.[] | [.name, .color, (.description // "")] | @tsv' > labels.tsv

# 2. Create on the target group (here: group id 6)
while IFS=$'\t' read -r name color desc; do
  api -X POST "$GL/groups/6/labels" \
    --data-urlencode "name=$name" --data-urlencode "color=$color" \
    --data-urlencode "description=$desc" | jq -r '.name // .message'
done < labels.tsv

# 3. Verify the target sees the same set
api "$GL/groups/6/labels?per_page=100" | jq -r '.[].name' | sort
```

- A group label needs `api` scope on both ends; project labels the same.
- Re-running step 2 on an existing label returns `400` "Label already
  exists" — harmless, but filter it if the loop should stay quiet.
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
  --data-urlencode "description@-" <<'EOF' | jq '{iid,web_url,labels}'
<body>
EOF
  -d "labels=type::feature"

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
