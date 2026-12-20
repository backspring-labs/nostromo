# The crew in the Buzz 1.0 world: owner-linked, remotely represented, Spark-executed

**Status: PROPOSED, revision 3, 2026-12-20.** It decides nothing, adds no graduation requirement to
the [1.0 commissioning plan](nostromo-1-0-commissioning-plan.md), and authorizes no live change.

- **Revision 2** answers the outside review of PR #75 at `60eefea`. That review approved A, the
  logging change, and asked for the strategy and the rehearsal to be revised before B runs.
- **Revision 3** follows the re-review at `d118d35`, which supported the direction. It bounds the live
  canary (no destructive owner-level test outside isolation), and adds configuration C6.
- **The evidence** is [the per-turn 403 record](../../infrastructure/jetson/evidence/turn-metric-403-2026-12-20.md).
- **The sources read** are block/buzz `relay-v0.3.0`, the crew's harness at `cc28660`, and
  block/buzz-app `v1.0.21`, read on 2026-12-20.
- **Each claim is tagged:** **READ** means seen in the code; **INFERRED** means reasoned from code
  read; **UNKNOWN** means only a live, isolated run settles it.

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

The proposal is a non-installable type such as `nostromo.spark/crew`. That value is a proposal, to
be confirmed in rehearsal.

## 4. The experiment matrix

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
This note's recommendation is unchanged by them. The Desktop half is still to run.

## 5. The undo, stated plainly

The link is first-write-wins, and nothing in relay 0.3.0 clears it (READ: no `SET … NULL` exists in
`buzz-db/src` or the migrations). Once a crew identity is linked, **its original state cannot be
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

## 6. The live sequence, if the rehearsal passes

Each step is separately approved, and none is authorized by the review:
1. **A disposable synthetic identity, on the live relay.** It's made a member, and set up as the
   chosen configuration requires: for example, linked through `ViaOwner`, given a tagged profile and
   a `30177`. It runs only a stub, never a model, and is measured in the owner's real Desktop. It is
   then archived. That tests the real relay and the real Desktop without touching a crew identity.

   **The canary's measurement set is bounded.** It covers mentionability, channel delivery, DMs,
   siblings, usage accounting, observation, inventory, the no-duplicate, no-credential and
   no-migration checks, Delete/Remove **on the synthetic agent only**, and reconnection and restart
   of the synthetic agent.

   **Prohibited in the live canary, and in every live step:**
   - removing the production owner from the roster;
   - banning the production owner;
   - archiving the production owner;
   - any other destructive or owner-level action against the production owner.

   A disposable agent does not isolate the consequences of revoking the production owner: those reach
   every one of the owner's agents and the owner's own access. **Revocation is tested only with
   synthetic owners, in the isolated rehearsal.**
2. **Then Brett,** local and cheap, as the first crew identity. It's one-way, per §5.
3. **Then the other five,** one at a time.

**The route** is supported admission (`remove-member`, then `ViaOwner`). A direct production
database write is not the normal solution, and isn't proposed.

## 7. Economics

- **NIP-AM stays an independent cross-check.** D-N16 is unchanged. The ledger reads session logs.
- **`token-report.sh`** is repaired separately, in PR #76.
- **The price table** is stale and needs a separate refresh.

## 8. Upstream

A proposed compatibility question to block/buzz and block/buzz-app is drafted in
[buzz-upstream-question-draft.md](buzz-upstream-question-draft.md). **It is not posted;** posting
needs the owner's approval.

## 9. Recommendation

1. **Merge A now,** as approved.
2. **Approve the isolated rehearsal, C1–C6.** The relay-side synthetic rehearsals run first,
   independently of preparing the Desktop host: another macOS user account, or another machine.
3. **Choose no destination before all six are measured.** C6 tests whether Desktop representation can
   be had with no permanent relay change. If it can, it is the reversible option, and C4's added value
   (accounting, the revocation hook) is weighed separately against C4 being one-way. Any choice that
   links waits for C5's measurements and for two answers in particular:
   - whether Desktop's Delete on an `elsewhere` agent archives the live identity;
   - whether owner revocation is acceptable as a whole-crew switch, given that it also depends on the
     owner's own membership.
4. **Treat live observation (C2–C5 with the flag) as a separate decision.** The flag is a launcher
   change, which is a guardrail.
5. **Keep B0 going independently.** A is its prerequisite, and nothing here gates it.
