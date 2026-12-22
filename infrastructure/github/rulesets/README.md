# Exported squad-ops rulesets

GitHub is the authority for these; these files are a committed copy so drift is detectable and the
boundary is reconstructable if a ruleset is deleted. They carry server-assigned fields (`id`, `node_id`,
timestamps, `_links`) which must be stripped before a restore.

Re-export after any change:

```sh
for id in 23189673 23189751; do
  name=$(gh api repos/backspring-labs/squad-ops/rulesets/$id --jq .name)
  gh api repos/backspring-labs/squad-ops/rulesets/$id > "infrastructure/github/rulesets/$name.json"
done
```

Compare what is live against what is committed:

```sh
for f in infrastructure/github/rulesets/*.json; do
  id=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["id"])' "$f")
  diff <(gh api repos/backspring-labs/squad-ops/rulesets/$id | python3 -m json.tool) \
       <(python3 -m json.tool "$f") && echo "$f unchanged"
done
```

`bypass_actors[].actor_id` is the **App id**, not the installation id: 4931663 is `nostromo-parker`,
4931773 is `nostromo-ripley`. `current_user_can_bypass: never` is the field that records the owner being
inside the boundary rather than above it.

## Nostromo's own `main`

`nostromo/main.json` is different: it is the source, written here first, and GitHub holds the copy. It
requires a pull request, a merge commit, and the `tests` and `secrets` checks from GitHub Actions, and
refuses force-pushes and deletion. Nobody bypasses it, admins included.

```sh
infrastructure/github/bin/verify-main-protection.py prove backspring-labs/nostromo-protection-lab   # what it allows and refuses
infrastructure/github/bin/verify-main-protection.py readback backspring-labs/nostromo               # is it what is live?
```

**It is the interim control of D-N17 (plan §9.2), not the full one.** It requires no approval, because the
sessions that write pull requests use the owner's own login, and GitHub doesn't let an author approve
their own. That login can also change the ruleset. Both end when the sessions have their own identity.
