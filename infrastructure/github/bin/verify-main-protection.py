#!/usr/bin/env python3
"""Nostromo main's protection: prove it on a test repository, read it back in production (plan §2.6, N0b).

  verify-main-protection.py prove                 apply the ruleset to the test repository; try what it must
                                                  allow and what it must refuse
  verify-main-protection.py readback OWNER/REPO   compare the live settings; changes nothing

The ruleset is infrastructure/github/rulesets/nostromo/main.json. `prove` rewrites main, so it changes one
repository only, LAB below, and only if GitHub itself shows that name with that ID. Neither command changes a
production setting: the owner applies the ruleset there. Uses the caller's own `gh` login. A result stands
for that login only: run by an admin, it shows that admin rights alone don't get past the rules. `readback`
needs a login that may edit the rulesets: GitHub shows nobody else who may bypass them.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import time

RULESET = pathlib.Path(__file__).resolve().parents[1] / "rulesets" / "nostromo" / "main.json"
# The one repository `prove` may change. One made again under this name has another ID, and is refused.
LAB = {"full_name": "backspring-labs/nostromo-protection-lab", "id": 1506548633}
# Job names as in .github/workflows/ci.yml. `tests` fails while a file called FAIL exists.
WORKFLOW = """name: ci
on:
  pull_request:
permissions: {contents: read}
jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with: {persist-credentials: false}
      - run: test ! -e FAIL
  secrets:
    runs-on: ubuntu-latest
    steps:
      - run: "true"
"""


def run(*cmd, cwd=None, data=None):
    try:
        p = subprocess.run(cmd, cwd=cwd, input=data, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", f"{cmd[0]} didn't answer ({type(e).__name__})"
    return p.returncode, p.stdout, (p.stderr + p.stdout).strip()


def api(path, method="GET", body=None):
    """(ok, the parsed answer, or why there is none: GitHub's message when it refused)."""
    cmd = ["gh", "api", "-X", method, path] + (["--input", "-"] if body is not None else [])
    code, out, everything = run(*cmd, data=None if body is None else json.dumps(body))
    try:
        answer = json.loads(out) if out.strip() else None
    except ValueError:
        return False, everything
    if code == 0:
        return True, answer
    return False, answer["message"] if isinstance(answer, dict) and "message" in answer else everything


def must(result):
    ok, answer = result
    if not ok:
        sys.exit(f"verify-main-protection: {answer}")
    return answer


NOT_SHOWN = "GitHub doesn't show it"
LOGIN = "Run this as an admin of the repository; `gh auth status` says which login you are using."


def differences(want, live, where="ruleset"):
    """What `live` lacks or changes from `want`. GitHub adds fields of its own, which are ignored, but
    never an extra rule, required check or bypass: lists must match in full. A field it leaves out is
    never read as empty."""
    if type(live) is not type(want):
        return [f"{where}: " + (NOT_SHOWN if live is None else f"{live!r}, not {want!r}")]
    if isinstance(want, dict):
        return [d for k, v in want.items() for d in differences(v, live.get(k), f"{where}.{k}")]
    if isinstance(want, list):
        def key(x): return str(x.get("type") or x.get("context") or x) if isinstance(x, dict) else str(x)
        a, b = {key(x): x for x in want}, {key(x): x for x in live}
        return ([f"{where}: {k} is missing" for k in a.keys() - b.keys()]
                + [f"{where}: {k} is extra" for k in b.keys() - a.keys()]
                + [d for k in a.keys() & b.keys() for d in differences(a[k], b[k], f"{where}.{k}")])
    return [] if want == live else [f"{where}: {live!r}, not {want!r}"]


def readback(repo):
    """Whether the whole ruleset is there and in force on main. Whatever GitHub doesn't show counts against it."""
    def read(path, kind):
        ok, answer = api(f"repos/{repo}/{path}")
        if not ok or not isinstance(answer, kind):
            sys.exit(f"verify-main-protection: {repo}: NOT VERIFIED: GitHub didn't show its {path}: {answer}. {LOGIN}")
        return answer
    want, found = json.loads(RULESET.read_text()), []
    rules = read("rulesets", list)  # an organization's own rulesets that apply are listed too
    mine = [r for r in rules if r.get("name") == want["name"] and r.get("source_type") == "Repository"]
    if not mine:
        found.append(f"no ruleset named {want['name']!r}")
    for r in mine:
        live = read(f"rulesets/{r.get('id')}", dict)
        found += differences(want, live)
        print(f"ruleset {r.get('id')}: {live.get('enforcement')}; this login can bypass it: {live.get('current_user_can_bypass', 'not shown')}")
    for r in rules:
        if r not in mine:
            print(f"also in force here: {r.get('name')!r} ({r.get('source_type')}, {r.get('enforcement')})")
    # The ruleset names the default branch, not main. So ask what holds on main itself.
    ids = {r.get("id") for r in mine}
    on_main = {r.get("type") for r in read("rules/branches/main", list) if r.get("ruleset_id") in ids}
    found += [f"{r['type']}: not in force on main" for r in want["rules"] if r["type"] not in on_main]
    for f in found:
        print(f"DIFFERS  {f}")
    if any(NOT_SHOWN in f for f in found):
        print("GitHub shows who may bypass a ruleset only to a login that may edit it. " + LOGIN)
    print(f"{repo}: " + ("NOT VERIFIED" if found else "matches the file, and is in force on main"))
    return not found


def prove():
    repo, lab = LAB["full_name"], f"repositories/{LAB['id']}"  # by its ID, a call can't reach another repository
    ok, seen = api(f"repos/{repo}")
    if not ok or not isinstance(seen, dict) or {k: seen.get(k) for k in LAB} != LAB:
        shown = f"{seen.get('full_name')} with ID {seen.get('id')}" if ok and isinstance(seen, dict) else seen
        sys.exit(f"verify-main-protection: refusing: this may change only {repo} with ID {LAB['id']}, and "
                 f"GitHub shows {shown}. Nothing was changed")
    start = must(api(f"{lab}/branches/main"))["commit"]["sha"]
    want, failed = json.loads(RULESET.read_text()), []
    stamp = time.strftime("%H%M%S")

    def check(name, passed, detail=""):
        print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"\n        {' '.join(detail.split())[:230]}" if detail else ""))
        if not passed:
            failed.append(name)

    def merge(number, method="merge", sha=None):
        return api(f"{lab}/pulls/{number}/merge", "PUT", {"merge_method": method, **({"sha": sha} if sha else {})})

    def refused(name, result, *because):
        ok, answer = result
        check(f"refused: {name}", not ok and any(b in str(answer) for b in because), "" if ok else str(answer))

    def finished(sha):
        for _ in range(60):
            runs = must(api(f"{lab}/commits/{sha}/check-runs"))["check_runs"]
            if len(runs) >= 2 and all(r["status"] == "completed" for r in runs):
                return {r["name"]: r["conclusion"] for r in runs}
            time.sleep(3)
        sys.exit("verify-main-protection: the test repository's checks never finished")

    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp) / "lab"

        def git(*args, quiet=True):
            # The test repository is public: its commits carry no one's name or address.
            code, _, text = run("git", "-c", "user.name=protection-lab", "-c", "user.email=protection-lab@example.invalid",
                                *args, cwd=d if d.exists() else tmp)
            if quiet and code:
                sys.exit(f"verify-main-protection: git {args[0]}: {text}")
            return code == 0, text

        git("clone", "-q", f"git@github.com:{repo}.git", "lab")
        if git("rev-parse", "origin/main")[1] != start:  # git goes by name, so tie the clone to the ID too
            sys.exit(f"verify-main-protection: refusing: git's {repo} isn't the repository with ID {LAB['id']}. Nothing was changed")
        # A known main, with the rules off while it is written, then on for everything after.
        for r in must(api(f"{lab}/rulesets")):
            must(api(f"{lab}/rulesets/{r['id']}", "DELETE"))
        git("checkout", "-q", "-B", "main")
        (d / ".github/workflows").mkdir(parents=True, exist_ok=True)
        (d / ".github/workflows/ci.yml").write_text(WORKFLOW)
        (d / "README.md").write_text("A test repository for branch rules. Nothing here is used.\n")
        (d / "run").write_text(stamp)
        git("add", "-A")
        git("commit", "-qm", f"base {stamp}")
        git("push", "-q", f"--force-with-lease=main:{start}", "origin", "main")
        must(api(f"{lab}/rulesets", "POST", want))

        def pull(name):
            git("checkout", "-q", "-B", f"{name}-{stamp}", "main")
            (d / {"bad": "FAIL"}.get(name, name)).write_text(stamp)
            if name == "unchecked":
                (d / ".github/workflows/ci.yml").unlink()
            git("add", "-A")
            git("commit", "-qm", name)
            git("push", "-q", "origin", "HEAD")
            made = must(api(f"{lab}/pulls", "POST", {"title": f"{name} {stamp}", "head": f"{name}-{stamp}", "base": "main"}))
            return made["number"], made["head"]["sha"]
        status = ("status check",)
        good, sha = pull("good")
        refused("a merge before its checks finish", merge(good), *status)
        bad, bad_sha = pull("bad")
        check("the good pull request's checks pass", set(finished(sha).values()) == {"success"})
        check("the bad one's tests fail", finished(bad_sha).get("tests") == "failure")
        refused("a merge with a failing check", merge(bad), *status)
        code, _, text = run("gh", "pr", "merge", str(bad), "--repo", repo, "--merge", "--admin")
        refused("the same merge with the admin override", (code == 0, text), *status)
        # It removes the workflow, so nothing real reports. Both checks are then reported by hand.
        unchecked, unchecked_sha = pull("unchecked")
        for context in ("tests", "secrets"):
            must(api(f"{lab}/statuses/{unchecked_sha}", "POST", {"state": "success", "context": context}))
        refused("a merge on checks reported by hand", merge(unchecked), "not set by the expected GitHub app")
        refused("a squash merge", merge(good, "squash"), "not allowed", "allowed", "merge method")
        refused("a rebase merge", merge(good, "rebase"), "not allowed", "allowed", "merge method")

        git("checkout", "-q", "main")
        git("commit", "-q", "--allow-empty", "-m", "direct")
        refused("a direct push to main", git("push", "origin", "main", quiet=False), "through a pull request")
        git("reset", "-q", "--hard", "origin/main")
        git("commit", "-q", "--amend", "-m", "rewritten")
        refused("a force-push to main", git("push", "--force", "origin", "main", quiet=False), "force-push")
        refused("deleting main", git("push", "origin", "--delete", "main", quiet=False), "refusing to delete the current branch", "Cannot delete this branch")
        # GitHub itself guards a default branch, so the rule is shown on another one, and then without it.
        git("push", "-q", "origin", "origin/main:refs/heads/deletable")
        also = {**want, "name": "deletable", "conditions": {"ref_name": {"include": ["refs/heads/deletable"], "exclude": []}}}
        rid = must(api(f"{lab}/rulesets", "POST", also))["id"]
        refused("deleting another branch under the same rules", git("push", "origin", "--delete", "deletable", quiet=False), "Cannot delete this branch")
        must(api(f"{lab}/rulesets/{rid}", "DELETE"))
        check("ALLOWED: deleting it once the rules are off it", git("push", "origin", "--delete", "deletable", quiet=False)[0])

        git("checkout", "-q", f"good-{stamp}")
        git("commit", "-q", "--allow-empty", "-m", "a later push")
        git("push", "-q", "origin", "HEAD")
        later = git("rev-parse", "HEAD")[1]
        for _ in range(30):  # GitHub's record of the pull request trails a push by a second or so
            if must(api(f"{lab}/pulls/{good}"))["head"]["sha"] == later:
                break
            time.sleep(1)
        refused("a merge of the head that was checked, after a later push", merge(good, sha=sha), "Head branch was modified")
        refused("a merge of the later push before its own checks", merge(good, sha=later), *status)
        check("the later push's checks pass", set(finished(later).values()) == {"success"})
        ok, answer = merge(good, sha=later)
        check("ALLOWED: a merge commit of a green pull request", ok and answer.get("merged") is True, "" if ok else str(answer))
        for number in (bad, unchecked):
            api(f"{lab}/pulls/{number}", "PATCH", {"state": "closed"})
    check("the test repository's settings match the file, and are in force on main", readback(repo))
    print(f"== {len(failed)} failed")
    return not failed


if __name__ == "__main__":
    if sys.argv[1:] == ["prove"]:
        sys.exit(0 if prove() else 1)
    if len(sys.argv) == 3 and sys.argv[1] == "readback":
        sys.exit(0 if readback(sys.argv[2]) else 1)
    sys.exit(__doc__)
