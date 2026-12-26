"""SquadOps restarts, or its sign-in server does, while the broker reads or submits: the campaign waits
and goes on, no paid call is wasted, and no write is sent twice. (#103 row 4, #16 item 3)"""
import http.client
import http.server
import io
import socket
import threading
import time
import urllib.error
from types import SimpleNamespace

import pytest

from runtime.campaigns.auth import API
from runtime.campaigns.automation import squadops_away
from runtime.campaigns.core import Refused
from test_campaign_automation import DECISION, RETURNED, REVIEW, finish, rpc, world  # noqa: F401 (world is a fixture)

CID = {"campaign": "cmp_test"}


def http_error(code):
    return urllib.error.HTTPError("http://x", code, "", {}, io.BytesIO(b"{}"))


def refusal(cause):
    """What the broker's own client raises when its request ends in `cause`."""
    client = API({"api_url": "http://127.0.0.1:9"})
    client.tokens["read"] = "token", time.time() + 300

    def fails(request, timeout):
        raise cause
    client.opener = SimpleNamespace(open=fails)
    with pytest.raises((Refused, http.client.HTTPException)) as raised:
        client("read", "GET", "/api/v1/campaigns/cmp_test", None)
    return raised.value


AWAY = {"nobody listens": urllib.error.URLError(ConnectionRefusedError()), "cut off": ConnectionResetError(),
        "too slow": TimeoutError(), "cut off in its answer": http.client.IncompleteRead(b"{"),
        **{f"HTTP {code}": http_error(code) for code in (502, 503, 504)}}


@pytest.mark.parametrize("cause", AWAY.values(), ids=AWAY)
def test_a_squadops_that_is_not_there_is_away(cause):
    assert squadops_away(refusal(cause))


@pytest.mark.parametrize("code", [401, 403, 404, 409, 422, 500])
def test_an_answer_is_not_away(code):
    assert not squadops_away(refusal(http_error(code)))


class Server(http.server.BaseHTTPRequestHandler):
    """Answers with the number of bytes that the path says, of the 100 that it announces."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()
        self.wfile.write(b'{"a":"' + b"x" * (int(self.path.rsplit("/", 1)[-1]) - 8) + b'"}')
        self.wfile.flush()
        self.connection.shutdown(socket.SHUT_RDWR)

    def log_message(self, *args):
        pass


def test_an_answer_cut_off_on_its_way_is_away_and_a_whole_one_is_read():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = API({"api_url": f"http://127.0.0.1:{server.server_port}"})
    client.tokens["read"] = "token", time.time() + 300
    try:
        assert client("read", "GET", "/api/v1/100", None) == {"a": "x" * 92}
        assert len(client.request("read", "GET", "/api/v1/100", None, limit=100)) == 100
        with pytest.raises(Refused) as cut:
            client("read", "GET", "/api/v1/99", None)
        with pytest.raises(Refused, match="exceeds the evidence packet limit") as long:
            client.request("read", "GET", "/api/v1/100", None, limit=50)
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(Refused) as gone:
        client("read", "GET", "/api/v1/100", None)
    assert squadops_away(cut.value) and squadops_away(gone.value) and not squadops_away(long.value)


def test_our_own_refusals_are_not_away():
    assert not squadops_away(Refused("more than one waiting gate; owner inspection required"))
    assert not squadops_away(OSError("lost after commit")) and not squadops_away(ValueError("SquadOps response unreadable"))


class Goes:
    """The runtime behind the client, gone for one read: the nth request from now, or none."""

    def __init__(self, api, cause=None):
        self.api, self.nth, self.count, self.cause = api, None, 0, cause or AWAY["HTTP 503"]

    def at(self, nth):
        self.nth, self.count = nth, 0

    def asked(self, method):
        self.count += 1
        if self.count == self.nth and method == "GET":
            raise refusal(self.cause)

    def __call__(self, principal, method, *rest):
        self.asked(method)
        return self.api(principal, method, *rest)

    def request(self, principal, method, *rest, **kwargs):
        self.asked(method)
        return self.api.request(principal, method, *rest, **kwargs)


def requests(broker, step):
    """How many requests a step makes when nothing fails."""
    broker.api.at(None)
    step()
    return broker.api.count


def control(store):
    return store.db.execute("SELECT state FROM automation").fetchone()[0]


def jobs(store):
    return [tuple(j) for j in store.db.execute("SELECT role,kind,state,reserved>0 FROM review_jobs ORDER BY rowid")]


@pytest.fixture
def away(world):  # noqa: F811
    broker, api, store = world
    broker.api = Goes(api)
    return broker, api, store


def advance(broker):
    return rpc(broker, "mother", "advance", CID)


def test_a_look_at_a_waiting_gate_is_taken_again_wherever_it_stopped(away):
    broker, api, store = away
    total = requests(broker, lambda: advance(broker))
    assert total >= 8
    store.db.execute("DELETE FROM review_jobs")
    for nth in range(1, total + 1):
        broker.api.at(nth)
        with pytest.raises(Refused, match="HTTP 503"):
            advance(broker)
        assert (control(store), jobs(store), api.posts) == ("active", [], []), nth
    broker.api.at(None)
    advance(broker)
    assert jobs(store) == [("ripley", "decision", "queued", 0)] and control(store) == "active"


@pytest.mark.parametrize("code", [404, 500])
def test_an_answer_that_is_an_error_still_goes_to_the_owner(away, code):
    broker, api, store = away
    broker.api.cause = http_error(code)
    broker.api.at(requests(broker, lambda: advance(broker)))
    store.db.execute("DELETE FROM review_jobs")
    broker.api.count = 0
    advance(broker)
    assert control(store) == "parked" and [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause"]


def test_the_records_are_read_once_for_a_gate(away):
    broker, _, store = away
    first = requests(broker, lambda: advance(broker))
    again = requests(broker, lambda: advance(broker))
    assert again < first
    job = rpc(broker, "ripley", "review-claim")
    # Her paid review is out. A record that can't be read any more changes nothing.
    broker.api.api.raw = b"not what its size and digest say"
    advance(broker)
    assert control(store) == "active" and finish(broker, job, DECISION) == {"stored": True}


def test_a_second_gate_is_still_asked_about(away):
    broker, api, store = away
    advance(broker)
    api.ledger[0]["version"] = 2
    api.cycle["runs"][0]["run_id"] = api.ledger[0]["run_id"] = api.meta["run_id"] = "run_test2"
    real = api.__class__.__call__
    api.__class__ = type("Second", (api.__class__,), {"__call__": lambda self, principal, method, path, payload: real(
        self, principal, method, path.replace("/runs/run_test2", "/runs/run_test"), payload)})
    advance(broker)
    assert [j[:2] for j in jobs(store)] == [("ripley", "decision")] * 2


@pytest.mark.parametrize("world", [1], indirect=True)
def test_a_paid_return_for_revision_goes_on_to_dallas(away):
    broker, api, store = away
    advance(broker)
    job = rpc(broker, "ripley", "review-claim")
    broker.api.at(1)
    assert finish(broker, job, RETURNED) == {"stored": True}
    assert control(store) == "active" and jobs(store)[1] == ("dallas", "review", "queued", 0) and not api.posts
    # The authority that couldn't be read then is read before Dallas's call.
    api.cycle["execution_overrides"]["campaign_proposal"]["max_revisions"] = 0
    broker.api.at(None)
    assert rpc(broker, "dallas", "review-claim") is None
    assert control(store) == "parked" and jobs(store)[1] == ("dallas", "review", "cancelled", 0)


@pytest.mark.parametrize("world", [1], indirect=True)
def test_a_paid_return_without_the_authority_still_goes_to_the_owner(away):
    broker, api, store = away
    advance(broker)
    job = rpc(broker, "ripley", "review-claim")
    api.cycle["execution_overrides"]["campaign_proposal"]["max_revisions"] = 0
    assert finish(broker, job, RETURNED) == {"stored": True, "parked": True}
    assert control(store) == "parked" and len(jobs(store)) == 1


@pytest.mark.parametrize("world", [1], indirect=True)
def test_a_claim_leaves_the_job_queued_and_unpaid(away):
    broker, _, store = away
    advance(broker)
    finish(broker, rpc(broker, "ripley", "review-claim"), RETURNED)
    before = jobs(store)
    total = requests(broker, lambda: rpc(broker, "dallas", "review-claim"))
    store.db.execute("UPDATE review_jobs SET state='queued',claimed=NULL,reserved=0 WHERE role='dallas'")
    assert total >= 6
    for nth in range(1, total + 1):
        broker.api.at(nth)
        with pytest.raises(Refused, match="HTTP 503"):
            rpc(broker, "dallas", "review-claim")
        assert (jobs(store), control(store)) == (before, "active"), nth
    broker.api.at(None)
    assert rpc(broker, "dallas", "review-claim")["role"] == "dallas"


def ruled(broker):
    """Both reviews are in; what is left is sending the ruling."""
    broker.api.at(None)
    advance(broker)
    finish(broker, rpc(broker, "ripley", "review-claim"), DECISION)
    finish(broker, rpc(broker, "dallas", "review-claim"), REVIEW)


class Shared:
    """The service's window for local inference, in the shared mode."""

    def close(self):
        pass

    def check_shared(self):
        pass


def test_a_ruling_is_sent_once_squadops_is_back(away):
    broker, api, store = away
    ruled(broker)
    broker.window = Shared()  # As the service has one: it reads who holds the box before the ruling is sent.
    for nth in range(1, 50):
        broker.api.at(nth)
        if rpc(broker, "ripley", "review-submit"):
            break
        assert (control(store), api.posts, jobs(store)[1][2]) == ("active", [], "done"), nth
    assert nth > 7  # Seven reads at least before the write, each of them lost once.
    assert [p[1].rsplit("/", 2)[-2:] for p in api.posts] == [["gates", "progress_increment_ruling"]]
    assert jobs(store)[1][2] == "submitted" and control(store) == "active"


def test_a_restart_during_mothers_own_pause_holds_nothing_up(away):
    # Exercise A pauses on purpose and exercise B restarts on purpose. A Campaign can meet both.
    broker, api, store = away
    ruled(broker)
    broker.window = Shared()
    rpc(broker, "mother", "pause", {**CID, "reason": "a planned pause"}, request_id="pause-1")
    for step in (lambda: advance(broker), lambda: rpc(broker, "ripley", "review-submit")):
        for nth in range(1, requests(broker, step) + 1):
            broker.api.at(nth)
            try:
                step()
            except Refused:
                pass
            assert (control(store), jobs(store)[1][2]) == ("active", "done"), nth
    assert [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause"]
    broker.api.at(None)
    rpc(broker, "mother", "resume", {**CID, "reason": "it is over"}, request_id="resume-1")
    assert rpc(broker, "ripley", "review-submit")
    assert [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause", "resume", "progress_increment_ruling"]


def test_a_ruling_refused_before_it_is_sent_still_goes_to_the_owner(away):
    broker, api, store = away
    ruled(broker)
    broker.api.cause = http_error(404)
    for nth in range(1, 50):
        broker.api.at(nth)
        with pytest.raises(Refused, match="HTTP 404"):
            rpc(broker, "ripley", "review-submit")
        if control(store) == "parked":
            break
    assert nth < 49 and [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause"]


@pytest.mark.parametrize("sent", [False, True], ids=["before SquadOps took it", "after SquadOps took it"])
def test_a_ruling_whose_answer_is_lost_is_never_sent_again(away, sent):
    broker, api, store = away
    ruled(broker)
    tries = []

    class Lost(Goes):
        def __call__(self, principal, method, path, payload):
            if method == "POST" and "/gates/" in path:
                tries.append(path)
                if sent:
                    self.api(principal, method, path, payload)
                raise refusal(AWAY["HTTP 503"])
            return self.api(principal, method, path, payload)
    broker.api = Lost(api)
    with pytest.raises(Refused, match="HTTP 503"):
        rpc(broker, "ripley", "review-submit")
    assert control(store) == "parked"
    for _ in range(2):
        rpc(broker, "ripley", "review-submit")
    assert len(tries) == 1


# How long it waits

@pytest.fixture
def clock(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(time, "time", lambda: now[0])
    return now


class Shut:
    """The runtime behind the client, with one route that never answers."""

    def __init__(self, api, part, cause="too slow"):
        self.api, self.part, self.cause = api, part, cause

    def asked(self, method, path):
        if method == "GET" and self.part in path:
            raise refusal(AWAY[self.cause])

    def __call__(self, principal, method, path, *rest):
        self.asked(method, path)
        return self.api(principal, method, path, *rest)

    def request(self, principal, method, path, *rest, **kwargs):
        self.asked(method, path)
        return self.api.request(principal, method, path, *rest, **kwargs)


def reason(store):
    return store.db.execute("SELECT reason FROM automation").fetchone()[0]


@pytest.mark.parametrize("cause", ["too slow", "cut off in its answer"])
def test_a_read_that_never_answers_goes_to_the_owner_after_ten_minutes(world, clock, cause):  # noqa: F811
    """SquadOps's own bound on a ruling only writes a row in its log, so nothing else would tell them."""
    broker, api, store = world
    broker.api, start = Shut(api, "/artifacts", cause), clock[0]
    for seconds in range(0, 600, 30):
        clock[0] = start + seconds
        with pytest.raises((Refused, http.client.HTTPException)):
            advance(broker)
        assert (control(store), api.posts) == ("active", []), seconds
    clock[0] = start + 600
    advance(broker)
    assert control(store) == "parked" and reason(store) == "SquadOps hasn't answered one of the crew's reads for ten minutes"
    assert [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause"]


@pytest.mark.parametrize("between", ["", "/api/v1/campaigns/cmp_test"], ids=["answered", "all of it away"])
def test_the_ten_minutes_are_of_one_fault(world, clock, between):  # noqa: F811
    """Neither a look that got its answers nor a time when nothing answers at all adds up with the next fault."""
    broker, api, store = world
    start = clock[0]
    broker.api = Shut(api, "/artifacts")
    with pytest.raises(Refused):
        advance(broker)
    clock[0], broker.api = start + 300, Shut(api, between or "nothing")
    if between:
        with pytest.raises(Refused):
            advance(broker)
    else:
        advance(broker)
        store.db.execute("DELETE FROM review_jobs")
    broker.api = Shut(api, "/artifacts")
    for seconds in (601, 1200):
        clock[0] = start + seconds
        with pytest.raises(Refused):
            advance(broker)
        assert control(store) == "active", seconds
    clock[0] = start + 1201
    advance(broker)
    assert control(store) == "parked"


def test_after_the_owners_answer_the_ten_minutes_start_anew(world, clock):  # noqa: F811
    broker, api, store = world
    broker.api, start = Shut(api, "/artifacts"), clock[0]
    with pytest.raises(Refused):
        advance(broker)
    clock[0] = start + 600
    advance(broker)
    assert control(store) == "parked"
    store.db.execute("UPDATE automation SET state='active'")
    api.campaign["state"], clock[0] = "awaiting_ruling", start + 630
    with pytest.raises(Refused):
        advance(broker)
    assert control(store) == "active"


@pytest.mark.parametrize("world", [1], indirect=True)
def test_a_claim_that_never_gets_its_answers_goes_to_the_owner(away, clock):
    broker, api, store = away
    advance(broker)
    finish(broker, rpc(broker, "ripley", "review-claim"), RETURNED)
    broker.api, start = Shut(api, "/cycles/cyc_test"), clock[0]
    held = broker.api.asked
    calls = [0]

    def later(method, path):  # The first two reads of a claim are answered; the authority's isn't.
        calls[0] += method == "GET" and "/cycles/cyc_test" in path and "/runs" not in path and "/artifacts" not in path
        if calls[0] > 1:
            held(method, path)
    broker.api.asked = later
    for seconds in (0, 599):
        clock[0], calls[0] = start + seconds, 0
        with pytest.raises(Refused, match="unreadable"):
            rpc(broker, "dallas", "review-claim")
        assert control(store) == "active", seconds
    clock[0], calls[0] = start + 600, 0
    assert rpc(broker, "dallas", "review-claim") is None
    assert control(store) == "parked" and jobs(store)[1] == ("dallas", "review", "cancelled", 0)


def test_a_ruling_that_cannot_be_sent_goes_to_the_owner_after_ten_minutes(away, clock):
    broker, api, store = away
    ruled(broker)
    broker.api, start = Shut(api, "/cycles/"), clock[0]
    for seconds in (0, 599):
        clock[0] = start + seconds
        assert rpc(broker, "ripley", "review-submit") is None
        assert (control(store), api.posts) == ("active", []), seconds
    clock[0] = start + 600
    assert rpc(broker, "ripley", "review-submit") is None
    assert control(store) == "parked" and [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["pause"]


def test_another_campaigns_ruling_does_not_wait(away, monkeypatch):
    from runtime.campaigns.automation import Automation
    broker, _, store = away
    ruled(broker)
    store.db.execute("INSERT INTO review_jobs(id,campaign,role,kind,state,payload,result) "
                     "SELECT 'job_other','cmp_other',role,kind,state,payload,result FROM review_jobs WHERE kind='review'")
    sent = []

    def one(self, cid, review, payload):
        if cid == "cmp_test":
            raise refusal(AWAY["HTTP 503"])
        sent.append(cid)
        return {"result": cid}
    monkeypatch.setattr(Automation, "submit_one", one)
    store.db.execute("UPDATE review_jobs SET payload=replace(payload,'\"request_id\":\"','\"request_id\":\"o') WHERE id='job_other'")
    assert rpc(broker, "ripley", "review-submit") == {"result": "cmp_other"} and sent == ["cmp_other"]


# Its sign-in server

@pytest.mark.parametrize("cause", AWAY.values(), ids=AWAY)
def test_a_sign_in_server_that_is_not_there_is_away_too(cause, monkeypatch):
    from runtime.campaigns import auth
    monkeypatch.setattr(auth, "assertion", lambda client: "signed")
    client = API({"api_url": "http://127.0.0.1:9", "clients": {"read": {"client_id": "c", "token_url": "http://127.0.0.1:9/t"}}})

    def fails(request, timeout):
        assert request.full_url.endswith("/t"), "nothing is sent to SquadOps without a token"
        raise cause
    client.opener = SimpleNamespace(open=fails)
    with pytest.raises(Refused, match="sign-in server unreadable; the request was not sent") as raised:
        client("read", "GET", "/api/v1/campaigns/cmp_test", None)
    assert squadops_away(raised.value)


@pytest.mark.parametrize("code", [400, 401, 403, 500])
def test_a_sign_in_that_is_refused_goes_to_the_owner(code, monkeypatch):
    from runtime.campaigns import auth
    monkeypatch.setattr(auth, "assertion", lambda client: "signed")
    client = API({"api_url": "http://127.0.0.1:9", "clients": {"read": {"client_id": "c", "token_url": "http://127.0.0.1:9/t"}}})

    def fails(request, timeout):
        raise http_error(code)
    client.opener = SimpleNamespace(open=fails)
    with pytest.raises(Refused, match="ask the owner to check provisioning") as raised:
        client("read", "GET", "/api/v1/campaigns/cmp_test", None)
    assert not squadops_away(raised.value)


def test_a_ruling_that_found_no_sign_in_server_is_sent_later(away):
    from runtime.campaigns.core import SIGN_IN_AWAY
    broker, api, store = away
    ruled(broker)

    class NoToken(Goes):
        def __call__(self, principal, method, path, payload):
            if method == "POST" and "/gates/" in path:
                raise Refused(SIGN_IN_AWAY)
            return self.api(principal, method, path, payload)
    broker.api = NoToken(api)
    assert rpc(broker, "ripley", "review-submit") is None
    assert (control(store), api.posts) == ("active", [])
    broker.api = api
    assert rpc(broker, "ripley", "review-submit") and [p[1].rsplit("/", 1)[-1] for p in api.posts] == ["progress_increment_ruling"]
