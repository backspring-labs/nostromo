"""Short-lived private_key_jwt authentication. No token files or credentials in argv."""
import base64
import http.client
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from .core import NotSent, Refused, RefusedBySquadOps, canonical


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def assertion(client, now=None):
    now = int(time.time()) if now is None else now
    header = b64(canonical({"alg": "RS256", "typ": "JWT", "kid": client["kid"]}).encode())
    claims = {"iss": client["client_id"], "sub": client["client_id"], "aud": client["token_url"],
              "iat": now, "exp": now + 60, "jti": str(uuid.uuid4())}
    message = (header + "." + b64(canonical(claims).encode())).encode()
    key = Path(client["key_file"])
    if key.is_symlink() or not key.is_file() or key.stat().st_mode & 0o077:
        raise NotSent("client signing key must be an owner-only regular file")
    result = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)],
                            input=message, capture_output=True, timeout=10)
    if result.returncode:
        raise NotSent("client assertion signing failed")
    return message.decode() + "." + b64(result.stdout)


# What a refusal of SquadOps's deploy service names beside its words, and the shape each may have.
DEPLOY_REFUSED = {"refusal": r"[a-z_]{1,64}", "record_id": r"dpl_[0-9a-f]{12}", "would_return_to": r"[0-9a-f]{40}",
                  "backup": r"[A-Za-z0-9_.-]{1,120}"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def said(error):
    """SquadOps's own words for a refusal, or None: its code, its message and the fields it names.

    Only the one shape it answers in since squad-ops #3703. An older answer lists the values that
    were sent, field by field, and nothing is read from it. The message can still name a value
    ("'everything' is not an escalation class"), so a caller shows it only where the request holds
    nothing private. Everything is bounded and made one line, because it is shown to the crew.
    """
    def line(text, most):
        return "".join(c if c.isprintable() else " " for c in text)[:most]
    try:
        told = json.loads(error.read(65537))["detail"]["error"]
        code, message = told["code"], told["message"]
        if not (isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code) and isinstance(message, str)):
            return None
        details = told["details"] if isinstance(told.get("details"), dict) else {}
        kept = {"code": code, "message": line(message, 400),
                "fields": [line(f["field"], 120) for f in (details.get("fields") or [])[:20]
                           if isinstance(f, dict) and isinstance(f.get("field"), str)]}
        if code == "DEPLOY_REFUSED":
            kept["deploy"] = {name: details[name] for name, shape in DEPLOY_REFUSED.items()
                              if isinstance(details.get(name), str) and re.fullmatch(shape, details[name])}
        return kept
    except Exception:
        return None


class API:
    def __init__(self, config):
        self.config = config
        self.opener = urllib.request.build_opener(NoRedirect)
        self.tokens = {}

    def agents(self):
        """Fixed, read-only public health route: each squad agent's built and deployed revision."""
        request = urllib.request.Request(self.config["api_url"].rstrip("/") + "/health/agents")
        try:
            with self.opener.open(request, timeout=15) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError()
            return json.loads(raw)
        except (OSError, ValueError):
            raise Refused("SquadOps agent health unreadable") from None

    def host(self):
        """Fixed, read-only public health route; never a caller-supplied URL or API pass-through."""
        request = urllib.request.Request(self.config["api_url"].rstrip("/") + "/health/host")
        try:
            with self.opener.open(request, timeout=15) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError()
            return json.loads(raw)
        except (OSError, ValueError):
            raise Refused("runtime box state unreadable; shared inference stays closed") from None

    def on_next(self, revision):
        """Whether SquadOps's branch `next` holds this commit: GitHub's public comparison, without a login.

        The second page leaves the files out, so the answer stays small. Unread is a refusal, never a yes.
        """
        request = urllib.request.Request(
            f"https://api.github.com/repos/backspring-labs/squad-ops/compare/{revision}...next?per_page=1&page=2",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "campaign-broker"})
        try:
            with self.opener.open(request, timeout=10) as response:
                raw = response.read(1048577)
            if len(raw) > 1048576:
                raise ValueError()
            return json.loads(raw)["status"] in {"ahead", "identical"}
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            raise Refused("GitHub didn't say whether `next` holds this commit; this wasn't sent to SquadOps") from None
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            raise Refused("GitHub didn't say whether `next` holds this commit; this wasn't sent to SquadOps") from None

    def token(self, principal):
        held = self.tokens.get(principal)
        if held and held[1] > time.time() + 20:
            return held[0]
        c = self.config["clients"][principal]
        form = {"grant_type": "client_credentials", "client_id": c["client_id"],
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": assertion(c)}
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        connect_url = c.get("token_connect_url", c["token_url"])
        if connect_url != c["token_url"]:
            # Host-local routing preserves the API's configured issuer without relaxing TLS policy.
            headers["Host"] = urllib.parse.urlsplit(c["token_url"]).netloc
        request = urllib.request.Request(connect_url, data=urllib.parse.urlencode(form).encode(), headers=headers)
        try:
            with self.opener.open(request, timeout=15) as response:
                data = json.loads(response.read(65536))
            token = data["access_token"]
            self.tokens[principal] = token, time.time() + min(int(data["expires_in"]), 300)
            return token
        except Exception as error:
            # No answer, or 502 to 504, as while it restarts. Any other answer is about our own key or client.
            if (error.code in {502, 503, 504} if isinstance(error, urllib.error.HTTPError)
                    else isinstance(error, (OSError, http.client.HTTPException))):
                from .core import SIGN_IN_AWAY
                raise NotSent(SIGN_IN_AWAY) from None
            raise NotSent("service authentication failed; ask the owner to check provisioning") from None

    def __call__(self, principal, method, path, body, *, query=None):
        raw = self.request(principal, method, path, body, query=query)
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            raise Refused("SquadOps response is not JSON") from None

    def request(self, principal, method, path, body, *, limit=1048576, page=None, query=None):
        if not path.startswith("/api/v1/") or ".." in path or "?" in path:
            raise Refused("invalid internal API path")
        if query is not None:
            # A broker-built query (the goals file's path), encoded here, never a caller's raw string.
            if page is not None or method != "GET" or not isinstance(query, dict) or not all(
                    isinstance(k, str) and isinstance(v, str) for k, v in query.items()):
                raise Refused("invalid internal API query")
            path += "?" + urllib.parse.urlencode(query)
        if page is not None:
            # Only internal evidence readers construct paging, never caller-supplied queries.
            offset, count = page
            if type(offset) is not int or not 0 <= offset <= 2000 or count != 100:
                raise Refused("invalid evidence page")
            path += "?" + urllib.parse.urlencode({"offset": offset, "limit": count})
        token = self.token(principal)
        # The deploy service is SquadOps's second address. It looks at the whole box before it answers, and the broker's
        # own caller waits for 90 s.
        own = self.config.get("clients", {}).get(principal, {}).get("api_url")
        request = urllib.request.Request((own or self.config["api_url"]).rstrip("/") + path,
                                         data=None if body is None else canonical(body).encode(),
                                         method=method, headers={"Authorization": "Bearer " + token,
                                                                 "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=70 if own else 30) as response:
                raw = response.read(limit + 1)
                # A bounded read of an answer cut off on its way gives what came, without an error.
                if len(raw) <= limit and getattr(response, "length", None):
                    raise ValueError()
            if len(raw) > limit:
                raise Refused("API response exceeds the evidence packet limit")
            return raw
        except urllib.error.HTTPError as e:
            # Error bodies may echo inputs or sensitive internal context. The text gives the status,
            # never the body. What SquadOps says in its one shape is kept beside it, bounded.
            raise RefusedBySquadOps(e.code, said(e)) from None
        except (OSError, ValueError):
            raise Refused("SquadOps response unreadable; do not infer success or retry a write") from None
