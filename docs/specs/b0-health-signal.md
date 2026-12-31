# B0 conditions 3–5: the communication health signal, detection and escalation

**Status: installed and running since 2026-12-21.** The owner adopted decisions D1–D5 on 2026-12-20 ("go with
your recommendations on D1–D5"). D1 merged in #81, and the service, the relay query and their install
scripts in #82, corrected in #85, #86 and #88 (all 2026-12-21). This document describes what was built.
§4 records its installation and live acceptance.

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
| A turn ended | `agent_returned agent=0 outcome="ok"`, and other wordings for the ways it can end otherwise (§2, "consuming") | failures only, at `warn` |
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
- **From the release that adds it on (2026-12-30), Mother's and Brett's journals also have the model's own words**
  (`acp::stream`) and the names of the tools it used (`acp::tool`), because their harness keeps no log. The watch
  reads only the harness's own lines. A text of several lines arrives as several journal lines, and only the first
  has a time, a level and a source in front.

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
`campaign-watch`. No model, and no Mother turn. Once a minute, it judges every role in the crew's
manifest and allowlist.

**Condition 3, the signal.** It pairs what the relay holds for a role with what the role's harness
admitted, one mention at a time:

| Read | What it gives |
|---|---|
| The relay, by the fixed query (D2) | Every `kind:9` mention of the role in the last day, in a channel it belongs to: at most 200 per role, one row each, with the author, the event id, the time received and the channel. comms-watch keeps those by the owner or an author on the role's allowlist (`crew/allowlist.yaml`), the lists the launcher passes to `--respond-to-allowlist` |
| The role's journal, from a saved cursor, since its unit started | Relay pings, connection losses and returns, admitted events with their channel, agents claimed and returned, the dispatch queue's depth, and progress |
| systemd | Whether the unit is enabled and active, its start time and its invocation: only to tell a stopped role from a running one, and one harness run from the next |

**The signal is the role's outstanding mentions:** those the relay holds that no admission accounts
for yet, and the age of the oldest. The first design compared only the newest mention with the last
admission. The review of #82 replaced that, because a later mention could hide a lost one.

Each minute it is written to `/opt/nostromo/state/comms/<role>.json`, for `crewctl` and the canvas to
show: the state and its evidence, any open incident, `last_ping`, `last_admitted`, `last_returned`,
`outstanding_mentions`, `work_since` and `metric_refused`. Neither shows it yet.

**Condition 4, detection.** Revised after review of #82 (2026-12-20). The service's state persists
across ticks and restarts in `/opt/nostromo/state/comms/watch.json` (see "The saved state", below).
Three things are judged, each ok, failing or unknown:

| Judged | Failing state | Rule (bounds are decision D3) |
|---|---|---|
| connection | `unreachable` | no `sent ping to relay` for 3 min, or a connection lost and not back for 3 min; or enabled, not paused and not running |
| receiving | `not_receiving` | Each mention by an answered author, received after the harness started, is outstanding until an `admitted event` in its channel, at or after it (30 s clock slack), accounts for it. Failing once the **oldest** outstanding mention is 3 min old; later mentions never postpone it. |
| consuming | `not_consuming` | Work is outstanding while an agent is claimed, the queue is non-empty, or an admission has had no dispatch after it. Failing when it has been outstanding 15 min with no progress (a tool call, a finished model call, a turn that ended `ok`). New admissions never move the deadline. Any other ending (cancelled, timed out, agent lost, an error) frees the agent and isn't progress. Failed work that the harness requeues keeps its deadline: a turn's progress counts against it only if the turn began before it. A turn that replaces a cancelled one counts as having begun when that one did. Until the replacement is claimed, the cancelled turn's start still counts, for its own work and for other work that has failed only once: for 15 min from the cancellation, and longer only while a turn begun in that time runs. Until the work fails a second time, another conversation's turn ending `ok` moves its deadline too, so work that failed once and is never taken up again isn't reported while others keep succeeding (#88, for #87). |

**Unanswered messages** (#146, 2026-12-26). A turn that ends `ok` may have posted nothing. That day two roles read a
message of the owner's and ended with an empty answer, and a third wrote its answer and never sent it. All three
turns were `ok`. In the logs of the four roles that keep them, since September, 9 of the 110 turns that the owner
started ended so, and all nine were real questions.

- **What is judged:** each message of the owner's that mentions a role, once the role is `healthy` and idle. A role
  that works, is stopped or isn't receiving is covered above.
- **What is an answer:** a post of the role's own in that thread, or at the top of the channel, made in a turn that had
  the message. The harness's journal names the conversation of each message that it admits and of each turn. A message
  belongs to the next turn that is claimed for its conversation, or, when nothing is left waiting, to the one that is
  running. If that turn fails and the harness tries its messages again, it belongs to the next one as well. A post in
  any other turn of the thread answers another question, whether that came before or after this one. So if the owner
  asks again within the three minutes and only the second message is answered, the first is still told of.
- **After a restart,** the turns from before it aren't known. A post made between the message and the restart counts,
  unless it reads like one of the programs' that post with a role's key (`AUTOMATED` in the script). After the restart
  only a post in a turn counts.
- **What the owner stopped isn't told of.** `!cancel` and `!rotate` stop the conversation that they are written in: the
  thread, or the whole channel for a role without `session_policy: thread` (none since Brett got it, 2026-12-30). `!shutdown` stops the role. The
  harness never admits these commands, so its own lines about them account for the mention.
- **What happens:** 3 min after the message, the owner is told in `#nostromo`, once for each message, with its link.
  It is no incident, it isn't repeated, and it starts no turn.
- **What it reads:** `buzz messages get` for the channel, with Mother's key, only while such a message isn't settled.
  Unreadable for 10 min, it makes the watch blind, like any other source.
- **What it can't tell:** whether the post answers the question. A role that only says "picked it up" has answered. So
  has Mother, if a program posts with her key in that thread while she works on it. Two messages that one turn had are
  both answered by its post.
- **What isn't judged:** a message in a channel that Mother isn't in, and those from before the first run.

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
- **The outbox:** notifications go into an outbox, saved each tick, and are posted in order to `#nostromo`,
  mentioning the owner only, through `buzz messages send` as campaign-watch does (D4).
  - **Order holds:** a post Buzz refuses holds back the rest, so a failure always precedes its
    recovery.
  - **Each item records** what was attempted, separately from what was delivered.
  - **Its size** is capped at 200 items. Only hourly repeats are ever dropped for it, oldest first.
- **Monitoring blindness:** any source (the relay, a role's journal or its unit record) unreadable
  for 10 min, or ticks failing outright for 10 min, opens the watch's own `comms-watch blind`
  incident, notified the same way. A tick that fails outright still delivers the outbox.
- **The saved state** (`watch.json`) holds the open incidents and the outbox, so losing it would lose
  alerts. It has two faults of its own, told apart from blindness, which is about the evidence the
  watch reads:

  | Fault | When | What the watch does |
  |---|---|---|
  | `not_usable` | The file exists but can't be read or parsed, or its incidents or outbox don't have the shape the service saves | No role is judged. The incidents and outbox stay in the file, and the watch resumes from them once it can be used |
  | `not_saved` | The state can't be written: a full disk, an unwritable directory, or a file gone bad since it was read | The state is kept in memory, and each tick continues from it. Monitoring goes on wherever evidence remains available, and each notification still goes out once. The first save that works writes the latest state (#84) |

  - **A file that can't be read or parsed is never overwritten,** including one that goes bad during a
    `not_saved` fault. Only a file that doesn't exist is a first run.
  - **Each fault is reported** after 10 min as `comms-watch's saved state`, then hourly, then its
    recovery. That incident and its outbox are held in memory, and the owner's key comes from
    `crew/allowlist.yaml`, so the report doesn't depend on the file it's about.
  - **Both kinds of fault at once** give both notices. Neither says anything about the other.
- **What a restart loses, an accepted limit** (the owner, 2026-12-21). Restarting the service while its
  state is `not_saved` resumes from the last state saved:
  - **Lost:** notifications queued since then and not yet delivered. A failure that still holds is
    detected and notified again. One that opened and recovered in between is never reported.
  - **Possibly repeated, once:** notifications delivered since then.
  - In either fault, a restart also starts the 10 min again, and drops an undelivered report of the
    fault.

  No second store is kept to avoid this: a database or broker isn't warranted.
- **What escalation doesn't depend on:** the failing role's harness, and Mother's model.

**The relay itself down** is the one case Buzz can't carry. An item that can't be posted has its
minimal form pushed to the owner's ntfy topic (D5): the subject, the state and the times, nothing
else. The item stays queued for `#nostromo`.
- **Retries:** a failed push is retried with backoff (1 min, doubling to at most 15 min) until it
  lands or the post does. A push that landed is never repeated. Pushes keep the outbox's order.
- **Repeats:** while Buzz is down, an open incident's hourly repeat still goes to ntfy. A newer repeat
  replaces an older one still waiting for Buzz, so Buzz's return brings one repeat, not a backlog.

**Testing.** The evaluator takes the saved state, journal lines and relay rows as inputs, and the
delivery takes its two senders. So the unit tests in CI (`tests/test_comms_watch.py`) need no Spark:
they run tick after tick, saving and reloading the state each time.

Per the plan, each failure is also seeded against the crew's own harness and a rehearsal relay, never
the live one. That is a script of its own, `rehearse-comms-watch.sh` (#83), on `rehearse-b0.sh`'s
topology with shortened bounds. comms-watch's own code judges each tick, fed by the real relay query:

| Seed | How |
|---|---|
| baseline | a mention, answered: `healthy` for 60 s, nothing outstanding, nothing posted |
| `not_consuming` | the stub agent stopped (`SIGSTOP`), then a mention |
| `not_receiving` | the link deafened, then a mention. It swallows the relay's events and passes its pings, so the role must not read `unreachable`. Seeded again 5 s after an answered mention in the same channel, inside the clock slack |
| `unreachable` | the harness frozen (`docker pause`), so it sends no pings |
| `degraded` | the relay unreadable for one tick: once on a healthy role, and once with an incident open, which must not close |

Each failure must be detected as its own state, in time, and then recovered, with exactly one failure
and one recovery posted and read back as the owner. Any other post in the run fails it.

**Unit-tested only, not rehearsed:** paused, disabled and unwatched roles; ntfy; Buzz refusing a
post; the watch's own blindness; a saved state that can't be used or saved, alone and together with
failed Buzz, ntfy and journals; a harness restart; progress keeping a long turn healthy; and every way a turn
ends, from the harness's own log lines.

## 3. What this deliberately leaves out

- **Detecting a lost event the relay never stored.** The signal compares against what the relay
  holds.
- **Unanswered messages by the crew.** Only the owner's are judged.
- **Unanswered owner messages without a mention.** The harness ignores those by design (PR #78's
  evidence).
- **The usage-metric 403** (`POST /events returned non-retriable HTTP 403`). It is a known, per-turn
  refusal until the owner-link decision. The service reads it as neither a failure nor a turn, and
  counts it separately (`metric_refused`), so condition 3 tells it apart from a refused reply.
- **Any change to buzz-acp,** or to the crew's flags beyond D1.

## 4. Build order

| Step | What | Status |
|---|---|---|
| 1 | The evaluator and its unit tests | Merged (#82) |
| 2 | The seeded failures on the rehearsal relay, with evidence | Run on the code as merged in #86, 2026-12-21, 19:07–19:11 ET, with the checks tightened after the review of #83: every seed detected and recovered in time, with exactly one failure and one recovery posted and read back. The script and its evidence are merged (#83). Run again on the code as merged in #88, 20:59–21:02 ET, with the same result (that PR's description) |
| 3 | The relay read path from the Spark (D2) | Merged (#82). Installed by the owner, 2026-12-21 (`install-relay-mentions.sh`) |
| 4 | The service, its unit and its install script (D4, D5) | Merged (#82, #85, #86, #88) and deployed (`55379c0`, 2026-12-21, 21:30 ET). Installed by the owner (`install-comms-watch.sh`), running since 21:52:37 ET. The owner then read all six roles as `healthy`, and Lambert as `disabled`. The Jetson's step (3) follows the Spark's within 10 min, or the watch reports itself blind once |
| 5 | Mother's and Brett's log level (D1) | Merged (#81) and deployed on 2026-12-20 at 22:53 ET, with both harnesses restarted onto it. **Checked** on 2026-12-21 at 21:26 ET, from the journals since each harness started (22.5–23.8 h): all six roles log at debug, with a relay ping every 30 s. The merged comms-watch, run over those lines, reads every role `healthy` throughout. No role took a turn in that time |
| 6 | Live acceptance: a seeded failure on a live role | **Passed,** 2026-12-21, as below. The seed is a `SIGSTOP` of an idle role's harness, its main process, and then `SIGCONT`: `unreachable`, while systemd still says active. `nostromo@spark` can do both without `sudo`: `systemctl kill --kill-whom=main --signal=SIGSTOP nostromo@ROLE`. `crewctl stop` is *not* one (systemd shows it). Nor is stopping the role's agent process, as first planned here: the harness restarts it after 60 s and answers (#83's evidence) |

**Before the service is activated** (the owner, 2026-12-21):
1. the rehearsal's evidence is reviewed (#83, approved and merged 2026-12-21);
2. the repeated notifications of #84 are corrected: **done**, merged in #85;
3. every way a turn ends is recognised (#87): **done**, merged in #88 on 2026-12-21. As merged in #86,
   a turn counted as finished only when it ended `ok`: after any other ending, an idle role would read
   `not_consuming` 15 min later, and a message failing on every retry could read `healthy`;
4. the owner approves the installation: **done**, 2026-12-21.

**Live acceptance** (2026-12-21, ET):
- **A silent role.** Ash's harness, idle, was frozen at 21:55:45 and thawed at 22:00:31, with the
  owner's approval. systemd called it active throughout. The owner saw both posts in `#nostromo`:
  unreachable, then recovered. Their times weren't noted. Ash was the same process afterwards, never
  restarted.
- **An ordinary turn.** Between 22:02 and 22:12 the owner mentioned Brett, who answered. By 22:33 the
  owner had seen no other post, well past the 15 min a false `not_consuming` would take.
- **The path to the owner's phone.** A test message, sent by hand from the Spark to the ntfy topic,
  arrived.
- **Not exercised live:** a `not_receiving` or `not_consuming` alert, seeded only on the rehearsal relay
  (step 2); and comms-watch's own ntfy push, sent only when Buzz can't take a post, which is unit-tested.

**The installers, tried on throwaway hosts** (2026-12-21, 21:14–21:22 ET, `3418c83`): Ubuntu 24.04 with real
systemd, journald and polkit as the Spark, and 22.04 with real sshd and sudo as the Jetson, with no
way out. The harness, `buzz` and the relay's database were stand-ins. Both installers ran, all six
roles read `healthy` over the real SSH path, and step 6's freeze and thaw gave one `unreachable` post
and one recovery, with no `sudo`, and none repeated when the service restarted in between.

**After it is installed, a deploy doesn't restart it.** `deploy-spark.sh` restarts a fixed list of
services, and `nostromo-comms-watch` isn't on it, nor in the supervisor's polkit rule. Until both
include it, each release that changes comms-watch needs `sudo systemctl restart nostromo-comms-watch`
on the Spark.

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
  - **As built (#82), it returns every mention of the last day,** at most 200 per pubkey, since
    detection matches them one by one (§2). comms-watch applies the author filter, on the Spark.
  - **As built (#82), one departure, agreed by the owner:** no Postgres role or grant. The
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
