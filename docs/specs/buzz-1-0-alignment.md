# The crew in the Buzz 1.0 world: owner-linked, remotely represented, Spark-executed

**Status: PROPOSED, revision 4, 2026-12-26.** It adds no graduation requirement to the
[1.0 commissioning plan](nostromo-1-0-commissioning-plan.md), and authorizes no live change. What it
recommends is decided by the plan's D-N21, on that ruling's merge. Each live step still needs the
owner's own word.

- **Revision 2** answers the outside review of PR #75 at `60eefea`. That review approved A, the
  logging change, and asked for the strategy and the rehearsal to be revised before B runs.
- **Revision 3** follows the re-review at `d118d35`, which supported the direction. It bounds the live
  canary (no destructive owner-level test outside isolation), and adds configuration C6.
- **Revision 4** follows what Buzz changed since. §0 says what, and what it does to the rest of this
  note. §4's Desktop half is withdrawn, and §6, §8 and §9 are rewritten.
- **The evidence** is [the per-turn 403 record](../../infrastructure/jetson/evidence/turn-metric-403-2026-12-20.md).
- **The sources read** are block/buzz `relay-v0.3.0`, the crew's harness at `cc28660`, and
  block/buzz-app `v1.0.21`, read on 2026-12-20. For revision 4: block/buzz `82f594193`, block/buzz-app
  up to `v1.0.22`, and the pull requests §0 names, read on 2026-12-26.
- **Each claim is tagged:** **MEASURED** means run, in isolation; **READ** means seen in the code;
  **INFERRED** means reasoned from code read; **UNKNOWN** means only a live, isolated run settles it.

## 0. What Buzz changed, as of 2026-12-26

| Change | What it does to the crew | Evidence |
|---|---|---|
| **The harness is deleted.** block/buzz #10347 (2026-12-10) removed `buzz-acp`, `buzz-agent` and `buzz-dev-mcp`. The last commit that has them is `7c7039f92` | All six active roles run on them. Our build keeps working, and gets no more fixes | READ |
| **The current adapters refuse the harness.** `claude-agent-acp` 0.120.1 and `codex-acp` 2.18.0 turn its handshake down | Neither adapter's pin can move until the harness is patched. *Since 2026-12-28 `claude-agent-acp` has a small program in front of it (`infrastructure/spark/acp-v1`), and runs at 0.120.1* | MEASURED, the handshake only |
| **The next relay records the owner by itself.** block/buzz #9575 links an agent that sends a valid owner tag at every admitted sign-in, for direct members too. It isn't in 0.3.0, the newest release | The first sign-in after the upgrade links each crew identity, for good (§5). C1, today's unlinked setup, can't be kept there | MEASURED on the unreleased relay `665118f74` |
| **The remote-agent back end for Kubernetes is retired** (block/buzz #10247). The one released kind of remote agent is hosted by Builderlab, on its own machines | Neither fits: the crew runs on the Spark, with its keys there | READ |
| **A host for one's own server is a draft.** `buzz-agent-host` (block/buzz-app #5451), with its screens in Desktop (#5444) | It is the likely successor of our harness. It makes new keys at pairing and can't take over a running agent. It runs goose, Codex and Claude Code. No limit on a turn's cost or rounds was found in it | READ in the drafts |
| **Desktop places an agent that runs elsewhere** and lets the owner stop its turns | Activity and Stop become possible for the crew, once linked | READ |

**The measurements** are in
[buzz-upstream-2026-12-26.md](../../infrastructure/jetson/evidence/buzz-upstream-2026-12-26.md).

**What this does to the choice between C1 and C6.** It is overtaken. Staying unlinked is no longer
the state that costs nothing: it means never upgrading the relay, or no longer sending the owner tag.
Without the tag a role can't write its core memory (READ: `buzz mem` finds the owner in the tag).

## 1. What revision 1 got wrong

- **It overstated what the owner link alone gives.** The link (`users.agent_owner_pubkey`) does
  give usage accounting and the revocation hook. It does **not**, by itself, give:
  - live observation, which also needs the harness's observer flag;
  - siblings, which come only from tagged profiles;
  - a place in Desktop's agent list, which comes only from an owner-signed `kind:30177` record.

  §2 separates the mechanisms.
- **It excluded owner-signed `kind:30177` records categorically,** on the strength of the legacy
  app's duplicate-spawn bug (block/buzz#7839). Buzz 1.0 places an agent whose key isn't on the device
  as `hosted` or `elsewhere`, and such an agent "never runs here". That exclusion is withdrawn
  pending experiment (§2, mechanism 5).
- **It treated "re-add membership" as an undo.** It isn't. No supported path clears the link (§5).
- **It implied that owner revocation stops the crew.** Relay revocation closes sockets and can
  refuse reconnection, but it cannot stop a process on the Spark or its tools outside the relay.
  `crewctl` and systemd stay the emergency stop.

## 2. The seven mechanisms, separately

- **(a)** is today: direct members; valid, unconditional NIP-OA tags; untagged profiles; no owner
  link.
- **(b)** is an owner link recorded through supported `ViaOwner` admission.
- **The table describes relay 0.3.0.** On the next relay, today's setup is linked without `ViaOwner` (§0).

| # | Mechanism | (a) today | (b) linked through `ViaOwner` | What else it needs | State of the evidence |
|---|---|---|---|---|---|
| 1 | **Relay admission** | `Member`. The tag is never read (`api/mod.rs:203–319`) | `ViaOwner(owner)`. Admission now depends on the owner's membership and on the tag verifying | Membership removed (`remove-member`) | READ. Side effects UNKNOWN: rate limits, `channel_add_policy`, `kind:13534`, `buzz mem set` |
| 2 | **Registered ownership** | `NULL` | Recorded, first-write-wins (`buzz-db/src/store/user.rs:382`). **No supported path clears it** | — | READ. The readers are listed in §5 |
| 3 | **NIP-AM `44200` accounting** | Refused with 403 | Accepted, and delivered only to `#p=self` (`api/bridge.rs:1989, 2059`) | Nothing more on the relay. Desktop's archive decodes them (`archive.mjs:115, 253`) | READ. Whether the archive subscription is on by default is UNKNOWN. Desktop's Usage plugin doesn't count agents not on the device |
| 4 | **NIP-AO `24200` live observation** | None published. The harness's `--relay-observer` flag is off (`config.rs:505–507`) and the launcher doesn't set it | Would be accepted (`handlers/event.rs:1351–1440`) **if the flag were set** | The flag, in the launcher, a guardrail; and Desktop's live subscription covering the agent | READ, except the coverage of the live subscription, UNKNOWN. **Metric acceptance proves nothing about observation.** |
| 5 | **Desktop `30177` inventory and placement** | None. Not in the owner's agent list | Same. The link doesn't create a record | An owner-signed `kind:30177` with `d=<agent pubkey>`, a `runtime` tag and a name. With no local key it is `elsewhere`, or `hosted` for a remote type, and "never runs here" (`types.ts:122–125`; `service.ts:7916–8074`) | READ for placement. INFERRED for no local credential or process. UNKNOWN for Delete/Remove, which may archive the **live** identity through NIP-IA, and for whether an installed local `runtime` type offers to set the agent up here. The harness ignores `30177` (READ) |
| 6 | **Sibling recognition** | None. The profiles are untagged, so crew-to-crew DMs are ignored | **Unchanged.** The link isn't consulted (`lib.rs:383–420, 1044–1097`) | Profiles signed **with** the NIP-OA tag | READ. Whether tagged profiles change Desktop 1.0's picker or member display is UNKNOWN. The legacy app hid them; 1.0's mention rules always include channel members (`mentions/README.md` §1) |
| 7 | **Revocation and reconnection** | Owner roster removal closes **no** crew socket and doesn't stop reconnection. An owner **ban** does block reconnection, through the tag cascade (`auth.rs:63–108`) | Owner removal or ban closes the crew's sockets and refuses reconnection (`state.rs:2307–2349`) | Owner-side action. The process and its non-relay tools (`gh`, the broker, providers) **keep running** | READ for sockets and reconnection. INFERRED for the process continuing. UNKNOWN for what happens in flight |

**Mentions don't depend on any of this.** A channel's members are always mention candidates in
Desktop 1.0, and ownership is "a ranking hint, not authorization" (READ, `mentions/README.md` §1).

## 3. The target

**Owner-linked, remotely represented, Spark-executed.** The relay knows each crew identity as the
owner's agent (mechanisms 1–3, and 7). The owner's Desktop lists each one as an agent running
elsewhere (5). The crew recognise each other as siblings (6). Live observation is a separate,
optional step (4). Execution stays where it is.

**Preserved, all of it:**
- exactly one executing process per crew identity;
- agent private keys only on the Spark;
- independent systemd supervision;
- no dependence on the Mac being available;
- the broker, governance and execution boundaries as they stand;
- `crewctl` as the authoritative emergency stop;
- the provider-side spending controls, and D-N16.

**Never part of it:**
- a crew key on the Mac;
- Desktop running a crew process;
- a `runtime` naming a harness type installed on the Mac.

**The listing waits for Buzz's own way** (revision 4). Revision 3 proposed a type of our own,
`nostromo.spark/crew`. The draft #5444 marks such an agent with a tag, `["remote", "self-hosted"]`, so
a type of our own would soon be the odd one out.

**One thing to test before any crew identity is listed that way:** in that draft, Delete on such an
agent archives its settings, removes its record **and takes it out of its channels** (READ, in the
draft's own tests). For a role that is still running, that would cut it off from its work.

## 4. The experiment matrix

**Revision 4: the Desktop half is withdrawn.** It needed a second macOS account, to choose between
configurations that the next relay settles by itself. What it would still have answered is measured
at the upgrade instead (§6), on a synthetic agent. The relay half ran, and its results stand for relay
0.3.0.

**Isolation.**
- **Identities:** synthetic ones only. One owner, and two agents, so that siblings can be tested.
- **Relay:** relay 0.3.0 restored from the newest backup set, on an internal network: the B0 and
  rollback rehearsal harness.
- **Harness:** the crew's own buzz-acp at `cc28660`. Its stub agent is extended to report usage, so
  that it publishes `44200`, and to honour a Stop if one arrives.
- **Desktop:** Desktop 1.0 under the **synthetic** owner. Desktop 1.0 has no separate profile or data
  directory, and its agent list needs the native app, so this needs **another macOS user account, or
  another machine. That's the owner's decision.** It is never run in the owner's own account, because
  that is the owner's real Buzz 1.0 data.

**Configurations.** Each is a fresh restore.

| | Configuration |
|---|---|
| C1 | Today's baseline: direct members, untagged profiles, no link |
| C2 | Owner-tag admission: membership removed, `ViaOwner` at reconnect, link recorded |
| C3 | C2, plus profiles signed with the tag |
| C4 | C3, plus an owner-signed `30177` per agent, with a non-installable `runtime` |
| C5 | C4, then direct membership restored: the state a "rollback" actually leaves |
| C6 | C1, plus an owner-signed `30177` per agent with the non-installable `runtime`: direct membership, untagged profiles, **no owner link**. Can Desktop representation be had with no permanent relay change? |

**Comparisons.** C6 is read against C1, for what the record alone adds, and against C4, for what
the link adds over it. No configuration is chosen as the destination until all six are measured.

**Measurements.** Each one is run in every configuration.

| Measure | Pass criterion | Evidence |
|---|---|---|
| Mentionability | The agent appears in Desktop's picker for the channel, and a mention reaches it | A Desktop screenshot; the harness journal's `admitted event` |
| Channel delivery | A message, a thread reply and a reaction are delivered both ways | Relay reads; the stub's log |
| DMs | Owner-to-agent and agent-to-agent DMs are delivered and answered (sibling DMs are expected only from C3) | The stub's log; the harness's sibling decision in the journal |
| Sibling recognition | `is_owner_or_sibling` is true between the two agents | The journal at debug |
| Usage accounting | `44200` is accepted, readable by the owner only (a non-owner query returns none), and appears in the Desktop archive | The relay access log; owner and non-owner reads; Desktop |
| Observation | With the flag set (C2–C5 only), `24200` reaches the owner's live observer | The relay access log; Desktop |
| Inventory | C4–C5: the agent is listed as `elsewhere`; no setup, import or credential prompt appears | Desktop UI; Desktop's identity store |
| No duplicate execution | Exactly one process holds the agent key, the one on the "Spark" side; none on the Desktop host | Process lists on both hosts |
| No local credentials | No identity in Desktop's store, no Keychain item for the agent, no key file | Desktop's `identities.json`; `security find-generic-password`; a file search |
| No key migration | The agent's private key exists only in its own environment | A file and Keychain search on the Desktop host |
| Delete/Remove | What Desktop's Delete does to an `elsewhere` agent: the record only, or a NIP-IA archive of the identity | Relay archive state; the agent's admission after |
| Revocation (**isolated, synthetic owners only; never on the live relay**) | Owner roster removal, and an owner ban: are sockets closed, is reconnection refused, does the process keep running, does an in-flight turn finish its non-relay tool calls | The relay log; the harness journal; process state; the stub's tool log |
| Reconnection and restart | A relay restart and a harness restart each recover, with B0's conditions 1–2 passing (`rehearse-b0.sh`) | The B0 verdict |
| Rollback | C5 compared with C1: what persists | The full measure set, diffed against C1 |

**Relay-side results, 2026-12-20:** C1–C6 were measured on fresh, closed rehearsal relays, with
synthetic identities and the crew's own harness. The results matrix, and what each result means for
§2's mechanisms, are in
[owner-link-rehearsal-2026-12-20.md](../../infrastructure/jetson/evidence/owner-link-rehearsal-2026-12-20.md).
The Desktop half did not run, and won't (revision 4).

## 5. The undo, stated plainly

The link is first-write-wins, and nothing in relay 0.3.0 clears it (READ: no `SET … NULL` exists in
`buzz-db/src` or the migrations). The unreleased relay doesn't either (READ at `82f594193`: only its
tests do). Once a crew identity is linked, **its original state cannot be
restored.** Re-adding membership returns admission to `Member` (C5), but every reader of the link
stays in force:
- the `44200` and `24200` gates;
- the owner recorded on each socket;
- revocation's agent sweep;
- invite and git ownership.

**The only full undo is a new identity**: a key rotation, with its own costs. So the decision to
link each crew identity is **one-way**. C5 measures the state that "rollback" actually leaves, so
that the decision is made knowing it. Revision 1 is corrected: re-adding membership is not a
complete undo.

## 6. The link comes with the relay upgrade

**There is no separate linking step any more.** Revision 3 took the crew's identities one at a time,
Brett first. The next relay links each one as it signs in, so the upgrade links all six at once, as
they reconnect (INFERRED from the measurement in §0).

**When:** at the first tagged relay release after 0.3.0, if the owner wants that release. Never from
an unreleased build, and never inside an exercise window. An upgrade also touches evidence already
accepted, so B0's reconnection and duplicate tests run again (plan §6).

**In order,** each on the owner's word:
1. **Rehearse on the Mac,** with synthetic identities, at the release's own image:
   - the upgrade itself, on a copy of our data (`rehearse-upgrade.sh`);
   - B0's conditions 1 and 2 (`rehearse-b0.sh`);
   - C1 of `rehearse-owner-link.sh`: the link, delivery, accounting, observation and revocation.
2. **Decide the link and the upgrade together,** knowing §5.
3. **Upgrade,** by the runbook, and read the link of all six roles afterwards.
4. **Then, as a change of its own, turn on live activity:** the harness's observer flag, in the
   launcher, which is a guardrail. One role first.
   - **Stop needs the patched harness (plan §2.2) first.** Every role keeps a session for each thread.
     Our build knows only a Stop for the whole channel, and refuses it when the role has more than one
     thread there. Stopping one thread came with block/buzz #10002, which `7c7039f92` has (READ).
   - **Until then Buzz has no stop at all.** This said that the owner's `!cancel` in a thread already does the same.
     It doesn't from the app: the harness wants exactly `!cancel` and the role in a tag, and the app always writes the
     name into the text (tried by the owner on 2026-12-28; READ in Buzz's own notes). Those notes give a
     command-line form, not tried here. What stops a turn today is `crewctl restart <role>`, which ends all of the role's turns.

**What the owner accepts with the link:**
- **It can't be undone,** except by giving a role a new identity (§5).
- **The crew's access follows the owner's.** On the unreleased relay, removing or banning the owner
  closed the agents' connections and refused their posts, though they were members in their own right
  (MEASURED). On 0.3.0 a removal stopped nothing. The relay refuses to remove its own owner, who is
  ours, so a removal could reach the crew only if the relay were handed to someone else (READ).

**Prohibited in every live step:** removing, banning or archiving the production owner, or any other
destructive act against that identity. Revocation is tested only with synthetic owners, in isolation.

## 7. Economics

- **NIP-AM stays an independent cross-check.** D-N16 is unchanged. The ledger reads session logs.
- **`token-report.sh`** is repaired separately, in PR #76.
- **The price table** is stale and needs a separate refresh.

## 8. Upstream

[The drafted question](buzz-upstream-question-draft.md) is **not posted**, and is out of date: Buzz has
answered its first question in code, and part of its second. What is worth asking now is whether
someone who runs agents on their own server should wait for `buzz-agent-host`, and whether an agent
can bring its existing key. Others have asked about the deleted harness in block/buzz #10375 and
block/buzz-app #5461; on 2026-12-26 neither had an answer from a maintainer. Posting needs the owner's
approval.

## 9. Recommendation

1. **Keep the harness for 1.0, and freeze its layer.** Prepare its handshake patch before exercise B
   (plan §2.2).
2. **Accept the link, together with the next tagged relay.** It brings usage accounting, live
   activity and Stop. The alternative is to stay on 0.3.0 for good, or to give up core memory.
3. **Then turn on live activity,** one role first, once the patched harness runs.
4. **Build no listing of our own.** Use Buzz's when it is released, after testing its Delete on a
   synthetic agent.
5. **Try `buzz-agent-host` once upstream has merged it,** with one throwaway agent (plan §2.2). Whether
   the crew moves to it is decided after 1.0.
