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

**Condition 4, detection.** A role is in one of four states:

| State | Rule (bounds are decision D3) |
|---|---|
| `unreachable` | no `sent ping to relay` for 3 min (6 missed pings), or the last connection line is a loss with no `connected` after it for 3 min |
| `not_receiving` | the relay holds a mention by an answered author, created more than 3 min ago, newer than `last_admitted` |
| `not_consuming` | `last_admitted` is newer than `last_returned` by more than `idle_timeout` + 5 min (15 min), with no `idle clock reset` progress line in that time |
| `healthy` | none of the above |

- **`unreachable` and `not_receiving` are the "silent failure" in the plan's first clause.**
  `not_consuming` is its second clause.
- **A harness below debug is `unwatched`, not a failure.** At `info` it logs no ping, so it would
  read as unreachable. Measured: Mother and Brett did, before D1. The launcher's own start line
  names the level, and the state is reported, never posted.
- **A paused role is not a failure.** Roles stopped by budget-watch, by `crewctl mode counted`, or
  disabled are reported as `paused` or `stopped`, with the reason, and never escalated.
- **systemd's "active" is read only to tell `stopped` from the rest.** It never makes a role healthy.

**Condition 5, escalation.**
- **On each transition** into a failure state, the service posts once to `#nostromo`, mentioning
  the owner. The post names:
  - the role and the state;
  - the evidence (the timestamps, and the event's channel and age);
  - the bound it crossed.
- **On recovery,** it posts once more. A role that stays failed is not re-posted every minute, only
  once an hour.
- **Posting** uses `buzz messages send` through the relay's HTTP API, as `campaign-watch` does.
- **What it doesn't depend on:** the failing role's harness, and Mother's model.

**The relay itself down** is the one case Buzz can't carry. The service then records the escalation,
retries, and delivers it through the out-of-band path (decision D5) if there is one.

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
