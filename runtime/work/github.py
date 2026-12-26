"""The work writer's two doors to GitHub: the tracking issues of this repository, under the writer's own App
(issues: write, here and nowhere else), and SquadOps's public issues and pull requests, read with no credential.
"""
import http.client
import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from ..campaigns.auth import NoRedirect, b64
from ..campaigns.core import Refused, canonical

API = "https://api.github.com"
SQUADOPS = "backspring-labs/squad-ops"


class Away(Exception):
    """GitHub gave no answer that settles anything: a read is asked again, and a write may have arrived."""


class GitHub:
    def __init__(self, config):
        self.config, self.held, self.login = config, None, None
        self.opener = urllib.request.build_opener(NoRedirect())

    # ---- the tracking issues --------------------------------------------------------------------
    def issue(self, number):
        """The issue as it is now, or None if it isn't there any more."""
        return self.ask("GET", f"/issues/{int(number)}", gone={301, 404, 410})

    def create(self, issue):
        return self.ask("POST", "/issues", {k: issue[k] for k in ("title", "body", "labels")})["number"]

    def update(self, number, issue):
        self.ask("PATCH", f"/issues/{int(number)}", {k: issue[k] for k in ("title", "body", "labels", "state")})

    # Anybody can write an issue or a comment here, with any words in it. Only the App's own count, and its author
    # says which those are: GitHub names the App on a comment, but not on an issue (measured 2026-12-25).
    def written(self):
        """Every issue that the App opened here, open and closed, for one whose creation had no answer. Anybody who
        may triage can change its labels, its title and its words, but not who opened it."""
        self.token()  # it comes with the App's name
        return self.own(self.pages(f"/issues?creator={quote(self.login)}&state=all&sort=created&direction=desc"))

    def comments(self, number):
        """The writer's own comments on an issue."""
        return self.own(self.pages(f"/issues/{int(number)}/comments?"))

    def own(self, found):
        return [one for one in found if (one.get("user") or {}).get("login") == self.login]

    def comment(self, number, body):
        self.ask("POST", f"/issues/{int(number)}/comments", {"body": body})

    def pages(self, path):
        found = []
        for page in range(1, 21):
            some = self.ask("GET", f"{path}&per_page=100&page={page}".replace("?&", "?"))
            found += some
            if len(some) < 100:
                return found
        raise Refused("a list on GitHub is longer than the writer reads; the owner has to look")

    # ---- SquadOps, which is public ---------------------------------------------------------------
    def squadops_issue(self, number):
        found = self.send("GET", f"/repos/{SQUADOPS}/issues/{int(number)}", None, None, gone={301, 404, 410})
        return None if found is None or "pull_request" in found else found

    def merged(self, number):
        """Whether a SquadOps pull request is merged, or None if there is no such one."""
        found = self.send("GET", f"/repos/{SQUADOPS}/pulls/{int(number)}", None, None, gone={301, 404, 410})
        return None if found is None else found.get("merged") is True

    # ---- requests --------------------------------------------------------------------------------
    def ask(self, method, path, body=None, gone=()):
        return self.send(method, f"/repos/{self.config['repository']}{path}", body, self.token(), gone)

    def signed(self):
        """The App's own word that it is the App, good for nine minutes. GitHub gives tokens for it."""
        key, now = Path(self.config["key_file"]), int(time.time())
        if not key.is_file() or key.is_symlink() or key.stat().st_mode & 0o077:
            raise Refused("the work writer's key must be an owner-only regular file")
        claims = {"iat": now - 60, "exp": now + 540, "iss": str(self.config["app_id"])}
        message = b64(b'{"alg":"RS256","typ":"JWT"}') + "." + b64(canonical(claims).encode())
        signed = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=message.encode(), capture_output=True, timeout=10)
        if signed.returncode:
            raise Refused("the work writer's key can't sign")
        return message + "." + b64(signed.stdout)

    def token(self):
        if self.held and self.held[1] > time.time() + 60:
            return self.held[0]
        now, signed = int(time.time()), self.signed()
        # A person's login can't have brackets, so nobody else can have this one.
        self.login = self.send("GET", "/app", None, signed)["slug"] + "[bot]"
        # Asked for no more than it needs, whatever the App may be given later.
        answer = self.send("POST", f"/app/installations/{int(self.config['installation_id'])}/access_tokens",
                           {"repositories": [self.config["repository"].split("/")[1]], "permissions": {"issues": "write"}},
                           signed)
        self.held = answer["token"], now + 3000
        return self.held[0]

    def limits(self):
        """What is wrong with what the App may do. Asked of GitHub itself, with a token that isn't narrowed."""
        app, wrong = f"/app/installations/{int(self.config['installation_id'])}", []
        found, wide = self.send("GET", app, None, self.signed()), self.send("POST", app + "/access_tokens", {}, self.signed())["token"]
        if found["permissions"] != {"issues": "write", "metadata": "read"}:
            wrong.append("its permissions are " + canonical(found["permissions"]))
        if found["events"]:
            wrong.append("it is sent events: " + ", ".join(found["events"]))
        reach = [r["full_name"] for r in self.send("GET", "/installation/repositories?per_page=100", None, wide)["repositories"]]
        if found["repository_selection"] != "selected" or reach != [self.config["repository"]]:
            wrong.append(f"it reaches {found['repository_selection']} repositories: " + ", ".join(reach))
        self.token()
        return wrong

    def send(self, method, path, body, token, gone=()):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "nostromo-work"}
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(API + path, None if body is None else canonical(body).encode(), headers, method=method)
        try:
            with self.opener.open(request, timeout=20) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code in gone:
                return None
            if error.code == 401:
                self.held = None
            limited = error.code == 429 or error.code == 403 and (
                error.headers.get("retry-after") or error.headers.get("x-ratelimit-remaining") == "0")
            if error.code >= 500 or error.code == 401 or limited:
                raise Away(f"GitHub answered {error.code}") from None
            raise Refused(f"GitHub refused the writer's request (HTTP {error.code})") from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise Away(f"no answer from GitHub ({type(error).__name__})") from None
