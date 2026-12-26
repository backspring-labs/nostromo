"""What the work writer asks of GitHub, request by request. The network is a stand-in; the signature is real."""
import base64
import http.client
import io
import json
import subprocess
import urllib.error

import pytest

from runtime.campaigns.core import Refused
from runtime.work.github import Away, GitHub

NOSTROMO, OPS = "/repos/backspring-labs/nostromo", "/repos/backspring-labs/squad-ops"
# As GitHub answers for issues and comments that Apps have written, read on 2026-12-25 from other public repositories.
ISSUE = {"body": "m", "user": {"login": "nostromo-work-record[bot]", "type": "Bot"}, "performed_via_github_app": None}
COMMENT = {**ISSUE, "performed_via_github_app": {"id": 77, "slug": "nostromo-work-record"}}


class Net:
    def __init__(self):
        self.asked, self.answers = [], {"/app": {"id": 77, "slug": "nostromo-work-record"}}

    def open(self, request, timeout):
        path = request.full_url.removeprefix("https://api.github.com")
        self.asked.append((request.get_method(), path, json.loads(request.data) if request.data else None, request.get_header("Authorization")))
        answer = {"token": "ghs_1"} if path.endswith("/access_tokens") and path not in self.answers else self.answers[path]
        if isinstance(answer, tuple):
            raise urllib.error.HTTPError(request.full_url, answer[0], "", answer[1], io.BytesIO(b"{}"))
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


@pytest.fixture(scope="session")
def key(tmp_path_factory):
    path = tmp_path_factory.mktemp("key") / "github-app.pem"
    subprocess.run(["openssl", "genrsa", "-out", str(path), "2048"], check=True, capture_output=True)
    path.chmod(0o600)
    return path


@pytest.fixture
def github(key):
    g = GitHub({"repository": "backspring-labs/nostromo", "app_id": 77, "installation_id": 88, "key_file": str(key)})
    g.opener = Net()
    return g


def test_the_token_can_write_issues_here_and_nothing_else(github, key, tmp_path):
    github.opener.answers[NOSTROMO + "/issues/5"] = {"number": 5}
    assert github.issue(5) == github.issue(5) == {"number": 5}
    who, (method, path, body, bearer), *rest = github.opener.asked
    assert who == ("GET", "/app", None, bearer)
    assert (method, path) == ("POST", "/app/installations/88/access_tokens")
    assert body == {"repositories": ["nostromo"], "permissions": {"issues": "write"}}
    assert [r[1] for r in rest] == [NOSTROMO + "/issues/5"] * 2 and {r[3] for r in rest} == {"Bearer ghs_1"}  # one token for both
    message, signature = bearer.removeprefix("Bearer ").rsplit(".", 1)
    (tmp_path / "s").write_bytes(base64.urlsafe_b64decode(signature + "=="))
    subprocess.run(["openssl", "rsa", "-in", str(key), "-pubout", "-out", str(tmp_path / "p")], check=True, capture_output=True)
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(tmp_path / "p"), "-signature", str(tmp_path / "s")], input=message.encode(), check=True, capture_output=True)
    claims = json.loads(base64.urlsafe_b64decode(message.split(".")[1] + "=="))
    assert claims["iss"] == "77" and claims["exp"] - claims["iat"] == 600


RIGHT = {"permissions": {"issues": "write", "metadata": "read"}, "events": [], "repository_selection": "selected"}


@pytest.mark.parametrize("change, repositories, wrong", [
    ({}, ["nostromo"], []), ({"permissions": {"issues": "write", "metadata": "read", "contents": "write"}}, ["nostromo"], ["its permissions are"]),
    ({"permissions": {"issues": "read", "metadata": "read"}}, ["nostromo"], ["its permissions are"]), ({"events": ["push"]}, ["nostromo"], ["it is sent events: push"]),
    ({}, ["nostromo", "squad-ops"], ["it reaches selected repositories"]), ({}, [], ["it reaches selected"]), ({"repository_selection": "all"}, ["nostromo"], ["it reaches all"])])
def test_the_check_says_what_the_app_can_do_too_much_or_too_little(github, change, repositories, wrong):
    github.opener.answers.update({"/app/installations/88": {**RIGHT, **change},
                                  "/installation/repositories?per_page=100": {"repositories": [{"full_name": "backspring-labs/" + r} for r in repositories]}})
    found = github.limits()
    assert len(found) == len(wrong) and all(f.startswith(w) for f, w in zip(found, wrong))
    # What it reaches is asked with a token that names no repository: one that does shows only that.
    assert [a[2] for a in github.opener.asked if a[1].endswith("/access_tokens")] == [{}, {"repositories": ["nostromo"], "permissions": {"issues": "write"}}]


def test_a_key_that_others_can_read_is_not_used(github, key):
    key.chmod(0o640)
    try:
        with pytest.raises(Refused, match="owner-only"):
            github.issue(5)
    finally:
        key.chmod(0o600)
    assert github.opener.asked == []


def test_a_key_that_is_gone_is_refused_in_words(github, tmp_path):
    github.config["key_file"] = str(tmp_path / "none.pem")
    with pytest.raises(Refused, match="owner-only"):
        github.issue(5)


def test_squadops_is_read_without_any_credential(github):
    github.opener.answers.update({OPS + "/issues/3": {"number": 3}, OPS + "/issues/4": {"number": 4, "pull_request": {}}, OPS + "/issues/5": (404, {}),
                                  OPS + "/pulls/6": {"merged": True}, OPS + "/pulls/7": {"merged": False}, OPS + "/pulls/8": (404, {})})
    assert github.squadops_issue(3) == {"number": 3} and github.squadops_issue(4) is None and github.squadops_issue(5) is None
    assert [github.merged(n) for n in (6, 7, 8)] == [True, False, None]
    assert {(method, bearer) for method, _, _, bearer in github.opener.asked} == {("GET", None)}


@pytest.mark.parametrize("answer", [(500, {}), (503, {}), (429, {}), (401, {}), (403, {"retry-after": "60"}), (403, {"x-ratelimit-remaining": "0"}),
                                    OSError("reset"), TimeoutError(), http.client.IncompleteRead(b"{"), b'{"numb'],
                         ids=["500", "503", "429", "401", "slow down", "no requests left", "reset", "timeout", "cut off", "half an answer"])
def test_no_usable_answer_settles_nothing(github, answer):
    github.opener.answers[NOSTROMO + "/issues/5"] = answer
    with pytest.raises(Away):
        github.update(5, {"title": "t", "body": "b", "labels": [], "state": "open"})
    assert github.held is None or answer != (401, {})


@pytest.mark.parametrize("status", [403, 422, 404, 410, 301])
def test_a_refusal_is_one(github, status):
    github.opener.answers[NOSTROMO + "/issues/5"] = status, {}
    with pytest.raises(Refused, match=f"HTTP {status}"):
        github.update(5, {"title": "t", "body": "b", "labels": [], "state": "open"})
    if status in (404, 410, 301):
        assert github.issue(5) is None
    else:
        with pytest.raises(Refused):
            github.issue(5)


def test_only_the_apps_own_comments_and_issues_count(github):
    """This repository is public: somebody else's comment could carry the writer's mark, and hide its notice."""
    others = [{**COMMENT, "user": user} for user in ({"login": "nostromo-work-record", "type": "User"}, {"login": "another[bot]", "type": "Bot"}, None)]
    github.opener.answers[NOSTROMO + "/issues/5/comments?per_page=100&page=1"] = [*others, COMMENT]
    # Asked for by its author, not by a label that anybody who may triage can take off (read on 2026-12-26: the filter
    # finds a bot's issues without any label, and answers for a bot that has none with an empty list).
    mine = NOSTROMO + "/issues?creator=nostromo-work-record%5Bbot%5D&state=all&sort=created&direction=desc&per_page=100&page=1"
    github.opener.answers[mine] = [ISSUE, *others]
    assert github.comments(5) == [COMMENT] and github.written() == [ISSUE]


def test_the_first_question_after_a_start_knows_who_the_app_is(github):
    github.opener.answers[NOSTROMO + "/issues?creator=nostromo-work-record%5Bbot%5D&state=all&sort=created&direction=desc&per_page=100&page=1"] = []
    assert github.login is None and github.written() == []


def test_a_long_list_is_read_to_its_end_and_never_cut(github):
    path = NOSTROMO + "/issues/5/comments?per_page=100&page="
    one = COMMENT
    github.opener.answers.update({path + "1": [one] * 100, path + "2": [one] * 3})
    assert len(github.comments(5)) == 103
    github.opener.answers.update({path + str(n): [one] * 100 for n in range(1, 21)})
    with pytest.raises(Refused, match="longer than the writer reads"):
        github.comments(5)


def test_writes_send_the_fields_and_nothing_more(github):
    issue = {"title": "t", "body": "b", "labels": ["l"], "state": "closed"}
    github.opener.answers.update({NOSTROMO + "/issues": {"number": 12}, NOSTROMO + "/issues/12": {}, NOSTROMO + "/issues/12/comments": {}})
    assert github.create(issue) == 12
    github.update(12, issue)
    github.comment(12, "c")
    assert [a[:3] for a in github.opener.asked[2:]] == [
        ("POST", NOSTROMO + "/issues", {"title": "t", "body": "b", "labels": ["l"]}), ("PATCH", NOSTROMO + "/issues/12", issue),
        ("POST", NOSTROMO + "/issues/12/comments", {"body": "c"})]
