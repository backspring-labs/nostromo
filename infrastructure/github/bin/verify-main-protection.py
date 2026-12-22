#!/usr/bin/env python3
"""Nostromo main's protection: prove it on a test repository, read it back in production (plan §2.6, N0b).

  verify-main-protection.py prove OWNER/NAME-protection-lab   apply the ruleset there; try what it must
                                                              allow and what it must refuse
  verify-main-protection.py readback OWNER/REPO               compare the live settings; changes nothing

The ruleset is infrastructure/github/rulesets/nostromo/main.json. `prove` rewrites its repository's main,
so it runs only on a repository named *-protection-lab. Neither command changes a production setting: the
owner applies the ruleset there. Uses the caller's own `gh` login. A result stands for that login only: run
by an admin, it shows that admin rights alone don't get past the rules.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import time

RULESET = pathlib.Path(__file__).resolve().parents[1] / "rulesets" / "nostromo" / "main.json"
LAB = "-protection-lab"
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
    p = subprocess.run(cmd, cwd=cwd, input=data, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout, (p.stderr + p.stdout).strip()


def api(path, method="GET", body=None):
    """(ok, the parsed answer, or GitHub's message when it refused)."""
    cmd = ["gh", "api", "-X", method, path] + (["--input", "-"] if body is not None else [])
    code, out, everything = run(*cmd, data=None if body is None else json.dumps(body))
    if code == 0:
        return True, json.loads(out) if out.strip() else None
    try:
        return False, json.loads(out)["message"]
    except (ValueError, KeyError, TypeError):
        return False, everything


def must(result):
    ok, answer = result
    if not ok:
        sys.exit(f"verify-main-protection: {answer}")
    return answer


def differences(want, live, where="ruleset"):
    """What `live` lacks or changes from `want`. GitHub adds fields of its own, which are ignored, but
    never an extra rule, required check or bypass: lists must match in full."""
    if isinstance(want, dict):
        if not isinstance(live, dict):
            return [f"{where}: missing"]
        return [d for k, v in want.items() for d in differences(v, live.get(k), f"{where}.{k}")]
    if isinstance(want, list):
        live = live or []
        def key(x): return str(x.get("type") or x.get("context") or x) if isinstance(x, dict) else str(x)
        a, b = {key(x): x for x in want}, {key(x): x for x in live}
        return ([f"{where}: {k} is missing" for k in a.keys() - b.keys()]
                + [f"{where}: {k} is extra" for k in b.keys() - a.keys()]
                + [d for k in a.keys() & b.keys() for d in differences(a[k], b[k], f"{where}.{k}")])
    return [] if want == live else [f"{where}: {live!r}, not {want!r}"]


def readback(repo):
    want, found = json.loads(RULESET.read_text()), []
    rules = must(api(f"repos/{repo}/rulesets"))  # an organization's own rulesets that apply are listed too
    mine = [r for r in rules if r["name"] == want["name"] and r["source_type"] == "Repository"]
    if not mine:
        found.append(f"no ruleset named {want['name']!r}")
    for r in mine:
        live = must(api(f"repos/{repo}/rulesets/{r['id']}"))
        found += differences(want, live)
        print(f"ruleset {r['id']}: {live['enforcement']}; this login can bypass it: {live.get('current_user_can_bypass')}")
    for r in rules:
        if r not in mine:
            print(f"also in force here: {r['name']!r} ({r['source_type']}, {r['enforcement']})")
    for f in found:
        print(f"DIFFERS  {f}")
    print(f"{repo}: " + ("differs from the file" if found else "matches the file"))
    return not found


def prove(repo):
    if not repo.endswith(LAB):
        sys.exit(f"verify-main-protection: refusing {repo}: prove rewrites main, so only a *{LAB} repository")
    must(api(f"repos/{repo}"))
    want, failed = json.loads(RULESET.read_text()), []
    stamp = time.strftime("%H%M%S")

    def check(name, passed, detail=""):
        print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"\n        {' '.join(detail.split())[:230]}" if detail else ""))
        if not passed:
            failed.append(name)

    def merge(number, method="merge", sha=None):
        return api(f"repos/{repo}/pulls/{number}/merge", "PUT", {"merge_method": method, **({"sha": sha} if sha else {})})

    def refused(name, result, *because):
        ok, answer = result
        check(f"refused: {name}", not ok and any(b in str(answer) for b in because), "" if ok else str(answer))

    def finished(sha):
        for _ in range(60):
            runs = must(api(f"repos/{repo}/commits/{sha}/check-runs"))["check_runs"]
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

        # A known main, with the rules off while it is written, then on for everything after.
        for r in must(api(f"repos/{repo}/rulesets")):
            must(api(f"repos/{repo}/rulesets/{r['id']}", "DELETE"))
        git("clone", "-q", f"git@github.com:{repo}.git", "lab")
        git("checkout", "-q", "-B", "main")
        (d / ".github/workflows").mkdir(parents=True, exist_ok=True)
        (d / ".github/workflows/ci.yml").write_text(WORKFLOW)
        (d / "README.md").write_text("A test repository for branch rules. Nothing here is used.\n")
        (d / "run").write_text(stamp)
        git("add", "-A")
        git("commit", "-qm", f"base {stamp}")
        git("push", "-q", "--force", "origin", "main")
        must(api(f"repos/{repo}/rulesets", "POST", want))

        def pull(name):
            git("checkout", "-q", "-B", f"{name}-{stamp}", "main")
            (d / {"bad": "FAIL"}.get(name, name)).write_text(stamp)
            if name == "unchecked":
                (d / ".github/workflows/ci.yml").unlink()
            git("add", "-A")
            git("commit", "-qm", name)
            git("push", "-q", "origin", "HEAD")
            made = must(api(f"repos/{repo}/pulls", "POST", {"title": f"{name} {stamp}", "head": f"{name}-{stamp}", "base": "main"}))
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
            must(api(f"repos/{repo}/statuses/{unchecked_sha}", "POST", {"state": "success", "context": context}))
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
        rid = must(api(f"repos/{repo}/rulesets", "POST", also))["id"]
        refused("deleting another branch under the same rules", git("push", "origin", "--delete", "deletable", quiet=False), "Cannot delete this branch")
        must(api(f"repos/{repo}/rulesets/{rid}", "DELETE"))
        check("ALLOWED: deleting it once the rules are off it", git("push", "origin", "--delete", "deletable", quiet=False)[0])

        git("checkout", "-q", f"good-{stamp}")
        git("commit", "-q", "--allow-empty", "-m", "a later push")
        git("push", "-q", "origin", "HEAD")
        later = git("rev-parse", "HEAD")[1]
        for _ in range(30):  # GitHub's record of the pull request trails a push by a second or so
            if must(api(f"repos/{repo}/pulls/{good}"))["head"]["sha"] == later:
                break
            time.sleep(1)
        refused("a merge of the head that was checked, after a later push", merge(good, sha=sha), "Head branch was modified")
        refused("a merge of the later push before its own checks", merge(good, sha=later), *status)
        check("the later push's checks pass", set(finished(later).values()) == {"success"})
        ok, answer = merge(good, sha=later)
        check("ALLOWED: a merge commit of a green pull request", ok and answer.get("merged") is True, "" if ok else str(answer))
        for number in (bad, unchecked):
            api(f"repos/{repo}/pulls/{number}", "PATCH", {"state": "closed"})
    check("the test repository's settings match the file", readback(repo))
    print(f"== {len(failed)} failed")
    return not failed


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("prove", "readback"):
        sys.exit(__doc__)
    sys.exit(0 if {"prove": prove, "readback": readback}[sys.argv[1]](sys.argv[2]) else 1)
