# B0 conditions 3–5: the communication health signal, detection and escalation

**Status: decisions D1–D5 adopted by the owner, 2026-12-20 ("go with your recommendations on
D1–D5"). Being built in the order of §4.**

This is the design for the last three of B0's five conditions (commissioning plan §2.2). Conditions 1
and 2, the dropped-connection and duplicate tests, are met on the rehearsal relay (PR #68; evidence
`infrastructure/jetson/evidence/b0-rehearsal-2026-12-20.md`). The plan's words:

> 3. **A communication health signal, measured without a model turn.** For each role, the time since
>    its harness last received an event, against the newest event the relay holds for that role's
>    channels and threads. It comes from the harness journal and the relay, reusing the existing
>    probes.
> 4. **Detection of silent failure.** The relay holds an event for a role that the role hasn't received
>    within a bound, or a role has received events and finished no turn within a bound.
> 5. **Escalation.** A deterministic service, not Mother, posts to `#nostromo` and to the owner when a
>    role becomes unreachable or stops consuming messages. **systemd's "active" is never the signal.**

G5 adds: every silent-failure detection in exercise B, real or seeded, reaches the owner.

## 1. What was measured (2026-12-20, read-only)

**The harness journal.** buzz-acp at `cc28660`, as the crew runs it:

| What | At `debug` (Ash, Ripley, Dallas, Parker) | At `info` (Mother, Brett) |
|---|---|---|
| An event admitted for a turn | `admitted event — resolved session scope channel_id=… scope=thread:…` | **nothing** |
| A turn finished | `agent_returned agent=0 outcome="ok"` | **nothing** |
| The connection alive | `sent ping to relay`, every 30 s | **nothing** |
| The connection lost or regained | `relay connection lost — reconnecting…`, `connected to relay`, `subscribed to channel …` | the same, at `info` and `warn` |
| Turn progress | `idle clock reset: tool call started` | nothing |

- **The harness doesn't log events it receives and filters out.** A message without a mention, or
  from an author it doesn't answer, leaves no line. So "the time since its harness last received an
  event" can only mean the last event it **admitted**. That is also the event that matters: one the
  role should act on.
- **Mother and Brett log at `info`,** the launcher's default for local roles (`launch-role.sh`: "local
  roles cost nothing per turn and stay quiet"). At that level the harness records neither admission
  nor completion, so neither condition can be computed for them.

**The relay.** Relay 0.3.0 (`75d38b6c`):
- **Its access log** records sign-ins (`"event":"auth"`), subscriptions (`req`), writes (`write`),
  HTTP calls and connection closes, with per-connection totals. It does **not** record delivery of an
  event to a subscriber.
- **Its database indexes every mention by recipient:** `event_mentions(pubkey_hex, event_id,
  event_created_at, channel_id, event_kind)`. With `channel_members` (current membership) and
  `events` (the author), that gives "the newest event the relay holds that mentions this role, in a
  channel it belongs to, from an author it answers".
- **`delivery_log` is for webhook subscriptions** and is empty here.

**The pairing works.** For each role, the relay's newest mention in its channels, against the
journal's last admitted event, read on the evening of 2026-12-20:

| Role | Relay: newest mention (ET) | Journal: last admitted (ET) |
|---|---|---|
| Mother | 12:23:42 | — (`info`) |
| Ash | 12:23:42 | 12:23:42 |
| Ripley | 12:23:42 | 12:23:42 |
| Dallas | 12:23:42 | 12:23:42 |
| Parker | 12:23:42 | 12:23:42 |
| Brett | 12:23:42 | — (`info`) |

The 12:23:42 mention is the owner's roll-call after the relay upgrade.

**Access today.**
- The Spark cannot reach the Jetson (`ssh nano` from `nostromo@spark`: host key verification
  failed; no key).
- The relay's database is reachable only inside the Jetson's Docker network.
- No alert path outside Buzz exists: no mail, push or SMS service is configured anywhere in the repo.

**Bounds already measured** (B0 rehearsal on relay 0.3.0):
- After a dropped connection: reconnected in 7 s, all missed events admitted 3 s later.
- After a silent cut: about 51 s to notice, then about 32 s to the last missed event's turn. That is
  about 85 s end to end, the worst measured.
- The harness's own turn limits (launcher defaults): `max_turn_duration` 7200 s, `idle_timeout` 600 s.

## 2. The design

One deterministic service on the Spark, **`nostromo-comms-watch`**, beside `budget-watch` and
`campaign-watch`. No model, and no Mother turn. Once a minute, for each enabled, running role:

**Condition 3, the signal.** Four timestamps per role:

| Field | Source |
|---|---|
| `last_ping` | journal: the last `sent ping to relay` |
| `last_admitted` | journal: the last `admitted event` |
| `last_returned` | journal: the last `agent_returned` |
| `relay_newest_for_role` | relay: the newest mention of the role, in a channel it belongs to, by the owner or an author on the role's allowlist (`crew/allowlist.yaml`), from the same lists the launcher passes to `--respond-to-allowlist` |

The signal is `relay_newest_for_role − last_admitted`, with the other fields for context. It is
written each minute to `/opt/nostromo/state/comms/<role>.json` and logged, so `crewctl` and the canvas
can show it.

**Condition 4, detection.** Revised after review of #82 (2026-12-20). The service's state persists
across ticks and restarts (`/opt/nostromo/state/comms/watch.json`). Three things are judged, each ok,
failing or unknown:

| Judged | Failing state | Rule (bounds are decision D3) |
|---|---|---|
| connection | `unreachable` | no `sent ping to relay` for 3 min, or a connection lost and not back for 3 min; or enabled, not paused and not running |
| receiving | `not_receiving` | Each mention by an answered author, received after the harness started, is outstanding until an `admitted event` in its channel, at or after it (30 s clock slack), accounts for it. Failing once the **oldest** outstanding mention is 3 min old; later mentions never postpone it. |
| consuming | `not_consuming` | Work is outstanding while an agent is claimed, the queue is non-empty, or an admission has had no dispatch after it. Failing when it has been outstanding 15 min with no progress (a tool call, a finished model call, a finished turn). New admissions never move the deadline. |

- **The state** is the first failing one; else `degraded` if any evidence is missing; else `healthy`.
- **All three need the journal.** An unreadable journal gives `degraded`: nothing fails and nothing
  recovers.
- **An unreadable relay** keeps already-known overdue mentions failing, and otherwise gives
  `degraded`.
- **An unreadable journal or unit record:** each read is a source that fails on its own, including
  by timing out. A role whose journal, or systemd's record of its unit (state, start time,
  invocation), can't be read is `degraded`. Its tracker and any open incident are kept, nothing fails
  or recovers until it reads again, and the other roles are judged as usual.
- **What the journal can't establish:** the admission line names a channel, not an event. So matching
  is by channel and time, not identity. An admission of something the relay query doesn't count can
  account for a lost mention in the same channel at about the same time. The window is bounded by
  the slack and a 10-min credit life.
- **A paused role is not a failure.** Roles stopped by budget-watch, by `crewctl mode counted`, or
  disabled are reported as `paused` or `disabled`, never escalated.
- **A harness below debug is `unwatched`.**
- **systemd's "active"** never makes a role healthy.

**Condition 5, escalation.**
- **Incidents:**
  - **Opening:** a failing state opens an incident, or changes the one open.
  - **Closing:** only `healthy` closes it. Missing evidence, a pause or a lowered log level never do.
  - **Notification:** on opening, on each change, hourly while open, and once on closing.
- **The outbox:** notifications go into a persisted outbox and are posted in order to `#nostromo`,
  mentioning the owner only, through `buzz messages send` as campaign-watch does (D4).
  - **Order holds:** a post Buzz refuses holds back the rest, so a failure always precedes its
    recovery.
  - **Each item records** what was attempted, separately from what was delivered.
- **Monitoring blindness:** any source (the relay, a role's journal or its unit record) unreadable
  for 10 min, or ticks failing outright for 10 min, opens the watch's own `comms-watch blind`
  incident, notified the same way. A tick that fails outright still delivers the outbox.
- **What escalation doesn't depend on:** the failing role's harness, and Mother's model.

**The relay itself down** is the one case Buzz can't carry. An item that can't be posted has its
minimal form pushed to the owner's ntfy topic (D5): the subject, the state and the times, nothing
else. The item stays queued for `#nostromo`.
- **Retries:** a failed push is retried with backoff (1 min, doubling to at most 15 min) until it
  lands or the post does. A push that landed is never repeated. Pushes keep the outbox's order.
- **Repeats:** while Buzz is down, an open incident's hourly repeat still goes to ntfy. A newer repeat
  replaces an older one still waiting for Buzz, so Buzz's return brings one repeat, not a backlog.

**Testing,** per the plan, on the rehearsal relay, never the live one. `rehearse-b0.sh`'s topology gets
a third phase that seeds each failure against the crew's harness:
- **`unreachable`:** a blackholed link;
- **`not_receiving`:** the link cut while a mention is published, with the restore held back;
- **`not_consuming`:** the stub agent stopped (`SIGSTOP`) after admitting an event.

The watch's evaluator, run against that run's journal and the throwaway relay's database, must:
- report each seeded failure within its bound;
- post it once to the rehearsal channel;
- post the recovery;
- report nothing for a healthy baseline and for a paused role.

The evaluator is a pure function of journal lines and relay rows, so its unit tests run in CI.

## 3. What this deliberately leaves out

- **Detecting a lost event the relay never stored.** The signal compares against what the relay
  holds.
- **Unanswered owner messages without a mention.** The harness ignores those by design (PR #78's
  evidence).
- **The usage-metric 403** (`POST /events returned non-retriable HTTP 403`). It is a known, per-turn
  refusal until the owner-link decision. The service reads it as neither a failure nor a turn, and
  will name it in a separate count, so condition 3 tells it apart from a refused reply.
- **Any change to buzz-acp,** or to the crew's flags beyond D1.

## 4. Build order

1. **The evaluator and its unit tests:** journal lines and relay rows in, states out. It needs only D3.
2. **The rehearsal's seeded failures** (`rehearse-b0.sh`, a new phase), with evidence. Needs D3.
3. **The relay read path** from the Spark. Needs D2, and the owner's `sudo` on both hosts.
4. **The service, its unit and its install script.** It needs D4 and D5, and the owner's `sudo`
   (`install-*.sh`, as for `budget-watch`).
5. **Mother's and Brett's log level.** Needs D1, then a rollout.
6. **Live acceptance:** a seeded failure on a live role, the owner's call when. For example, `crewctl
   stop` is *not* one (systemd shows it). A `SIGSTOP` of the role's agent process is.

## 5. The owner's decisions (adopted 2026-12-20, as recommended)

- **D1. Mother's and Brett's harness log level.**
  - **Proposed:** `buzz_acp=debug` for every role, which changes the launcher's default for local
    roles.
  - **Cost:** about 2,900 ping lines a day per role, plus a few per turn. The four metered roles
    already log this.
  - **Without it,** conditions 3 and 4 can't be met for Mother and Brett.
- **D2. The relay read path.**
  - **Proposed:**
    - a dedicated account on the Jetson, holding the Spark's key, restricted by `authorized_keys`
      to one forced command;
    - that command runs one fixed query as a **read-only** Postgres role (`SELECT` on
      `event_mentions`, `channel_members` and `events` only);
    - it returns, per pubkey, the newest qualifying mention.
  - **As built (#82), one departure, for the owner's agreement:** no Postgres role or grant. The
    relay's backups are restored with `pg_restore --exit-on-error`. A grant to a role the restore
    target lacks would fail every restore. So the fixed, root-owned query instead runs as the relay's
    user, in a session forced read-only (`default_transaction_read_only=on`). On the live relay,
    that session refuses even `CREATE TEMP TABLE`.
  - **The residual privilege:** the query connects as `buzz`, the tables' owner. What contains that is
    the path:
    - the key is `restrict`ed to one forced command;
    - sudoers allows one root-owned file;
    - the file takes only up to 16 lowercase hex keys, within 10 s;
    - it runs one read-only statement with a timeout.

    The review of #82 accepted this in principle.
  - **Verified over a real SSH path,** with the real installer in a throwaway container
    (`verify-relay-mentions-ssh.sh`): 10 of 10 checks pass.
  - **Alternative, rejected:** a monitoring Buzz identity added to the crew's channels. It can't see
    the roles' DMs, and it would be a production identity and membership change.
- **D3. The bounds.**
  - **Proposed:** 3 min for `unreachable` and `not_receiving`, about twice the worst measured
    recovery (85 s); 15 min for `not_consuming`, the harness's idle timeout plus 5.
  - Re-posting an open failure once an hour.
- **D4. The posting identity.**
  - **Proposed:** Mother's Buzz key, through the same mechanism `campaign-watch` already uses to post
    as a deterministic service, with each post marked as automated. No new identity.
  - **Alternative:** a new "Nostromo" system identity, a member of `#nostromo` only. Clearer
    authorship, but a new production identity.
- **D5. The relay-down path.**
  - **Proposed:** an out-of-band push to the owner, used only when Buzz can't take the post.
  - **Concretely, ntfy:** one HTTPS POST to a topic whose name is a random secret, held like the
    crew's other secrets; the owner subscribes in the ntfy app. The push carries only the role, the
    state and its timestamps, never message content. That is the same as the `#nostromo` post.
  - **Alternative:** none. Then condition 5 doesn't hold while the relay itself is down. The owner
    would notice Buzz is down, but not from the service.
