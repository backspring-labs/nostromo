# The crew in the Buzz 1.0 world: what the turn metric was for, and where Nostromo should stand

**Status: PROPOSED, 2026-12-20, for outside review.** It decides nothing, and it adds no graduation
requirement to the [1.0 commissioning plan](nostromo-1-0-commissioning-plan.md). The evidence it
rests on is [the per-turn 403 record](../../infrastructure/jetson/evidence/turn-metric-403-2026-12-20.md).
Code references are to block/buzz `relay-v0.3.0` and the crew's harness build `cc28660`, and to
block/buzz-app `v1.0.21`, read on 2026-12-20.

## 1. The question

**What was found.** The relay refuses the crew's `kind:44200` turn metric on every turn, because it has
no record of the owner as the crew's owner.

**What fixing it raises.** Buzz 1.0, the relay at 0.3.0 and Desktop at 1.0, is built around an
**owner–agent model**, and Nostromo's crew sits partly outside it. Two questions follow:
- Should the crew be brought inside that model, and how far?
- Does doing so serve Nostromo 1.0, or only tidy up a log line?

## 2. What the turn metric was built for

From NIP-AM (`docs/nips/NIP-AM.md`):
- **The purpose:** "durable, harness-independent usage accounting — the equivalent of a metered bill
  — for cost attribution, budgeting, and capacity planning."
- **The record:** one per completed turn, encrypted to the owner, so that the relay and third parties
  learn nothing. It holds token counts, cache reads and writes, model, an estimated cost, and
  correlation identifiers.
- **Its companion:** NIP-AO's `kind:24200` is the same channel made ephemeral: live telemetry that
  relays must not store. NIP-AM is the durable half, the one that can answer "how many tokens did my
  agents use last week?".
- **Its limit, by design:** costs "are estimates … advisory, not billing records". A cost without a
  proven billing identity is "price unknown".
- **Its consumer:** the owner's client. Buzz 1.0's agent observer and archive decrypt `24200` and
  `44200` for the viewer, if the viewer is the owner, 90 days back
  (`browser-host/agent-observer.mjs`, `src-tauri/src/relay/agent.rs`).

**For Nostromo**, this is per-turn usage for every role, the local ones included, in one place,
readable only by the owner. Today the crew's own usage comes only from each role's session logs
(`token-report.sh`, which is currently broken, and D-N16's ledger design).

## 3. The owner–agent model in Buzz 1.0, as read from the code

1. **An agent proves its owner** with a NIP-OA tag: the owner's signature over the agent's key and a
   conditions string. buzz-acp sends it on every signed event, from `BUZZ_AUTH_TAG`.
2. **The relay records the link** (`users.agent_owner_pubkey`, first-write-wins) when it admits an
   agent through that tag. On a closed relay, that is when the agent isn't a member itself but its
   owner is (`MembershipDecision::ViaOwner`).
3. **The link carries authority.**
   - Only the owner may receive the agent's metrics.
   - The owner's client may observe the agent.
   - **Revoking the owner closes the agent's live sockets** ("revoking that owner then closes the
     socket with no database read", `handlers/auth.rs`, `admitted_owner`).
   - Agents of the same owner recognise each other as siblings.
4. **Desktop 1.0 executes agents through plugins on the owner's machine** ("Plugin runtimes own agent
   execution", buzz-app `crates/agent-controller`). It keeps their identities in its own store.

So, in Buzz 1.0, an agent is **an identity the relay knows to be the owner's**, and the app's owner
features (observation, metrics, revocation, siblings) hang off that link.

## 4. Where the crew sits

| | Buzz 1.0's assumption | Nostromo's crew |
|---|---|---|
| Where agents run | Desktop's plugin runtimes, on the owner's machine | systemd on the Spark, one Unix account per role. The Mac runs no agents (Operating Model §35.4) |
| How the relay admits them | Through the owner's tag (`ViaOwner`) | **As members in their own right** (`Member`). The tag is carried but never read at admission |
| The owner link | Recorded | **Never recorded**: `NULL` for all six |
| Their tags | Owner-signed | Owner-signed, with **empty conditions**: unconditional, and never expiring |

**What the missing link costs today:**
- **Every turn metric is refused,** so a usage record of the whole crew's life is lost.
- **Revoking the owner wouldn't close the crew's sockets.** Each crew identity is admitted on its own
  membership, with no owner on its socket (`admitted_owner` returns the stored link, `NULL`). So the
  owner's revocation, which Buzz offers as the way to stop an owner's agents at once, doesn't reach
  them. *Read from the code, not tested.* Stopping the crew is done on the Spark (`crewctl`,
  systemd).
- **Crew-to-crew DMs are treated as non-sibling and ignored.** Recorded 2026-09-28; it never worked.
- **Archiving a crew identity (NIP-IA) needs the owner attestation**, and the crew's untagged
  profiles lost it on 2026-09-28.
- **The owner's Buzz 1.0 can't observe the crew** as its agents. Whether it lists agents it didn't
  create is still unread.

**What staying outside has protected:**
- Desktop didn't class the crew as agents, so they stayed in the `@` picker. In the legacy app,
  being classed as an agent hid them (the 2026-09-28 finding).
- No Desktop-managed record exists that would make an `@` spawn a second copy (block/buzz#7839).

## 5. The proposed target: owner-linked, Spark-executed

**The relay recognises each crew identity as the owner's agent. Execution stays on the Spark.**

- **In:** the owner link recorded. That brings the turn metrics stored, the owner's observer, owner
  revocation reaching the crew, and siblings.
- **Out:**
  - Desktop-managed crew agents;
  - Desktop running any crew process;
  - owner-signed `kind:30177` managed records (block/buzz#7839);
  - any change to where keys live (each role's own home on the Spark).
- **Unchanged:**
  - the crew's systemd supervision, accounts and broker;
  - the provider-side caps and `budget-watch`;
  - the cost of record, which G7 says is the provider's;
  - D-N18's scope.

**How it would be reached:** plan B, in the evidence record. That's a rehearsal of the two routes:
- the crew admitted through their tags;
- the link written directly.

Then a live canary, Brett, then the other five, each separately approved. The rehearsal's main
question is the one the legacy app answered badly: **does the crew stay `@`-mentionable and
reachable once the relay calls them agents?**

## 6. How it bears on Nostromo 1.0 (no new requirements)

| Plan item | Bearing |
|---|---|
| **B0** (§2.2), conditions 3–5 | **A** is the prerequisite. With every target's warnings logged, the signal can treat a refused metric as expected and still flag a refused reply. B removes the refusal. |
| **G5** communication | Unchanged in kind. B must show the crew still reachable (rehearsal step 3). |
| **G7 / §2.10** economics | The metrics would be a **cross-check**, and the only per-turn source for the local roles. Using them in the N2 ledger would amend D-N16, which reads session logs. That's an owner decision at N2, not here. |
| **§2.6 / GOVERNANCE** controls | Owner revocation reaching the crew would be a **new emergency stop**, documented, then verified by a rehearsed revocation. It's a candidate for GOVERNANCE §3's table, not a graduation row. |
| **G11** open items | The 403 isn't a Nostromo issue today. If B is adopted, it's tracked by the plan's own record. |

## 7. Risks and unknowns

1. **Client classification.** Desktop 1.0 may treat linked agents differently in mentions or member
   lists. That is unread, and is the rehearsal's first question.
2. **The link is permanent.** It's first-write-wins, with no admin command to clear it, so route 1 has
   no clean undo. Route 2 can be undone with a hand write and a restart.
3. **Admission comes to depend on the owner** (route 1). If the owner's membership lapses, or the
   owner is revoked, the whole crew drops. That is the kill switch working as designed, and also a new
   single point of failure.
4. **Unconditional tags.** The crew's tags never expire. Under route 1 they become the crew's
   admission credential. Whether to re-mint them with conditions, such as an expiry, is a separate
   question.
5. **Upstream drift.** The cause is a relay behaviour: tags aren't read for direct members on a closed
   relay. Upstream might change it, for better or worse. Option C, raising it with block/buzz, is the
   owner's call, because it's posting to an outside project.
6. **New identities.** Lambert at activation, and any key rotation, need the same step. Route 1
   handles it by never adding the identity as a member.

## 8. Questions for the reviewer

1. **A:** is keeping every target's warnings (`warn,buzz_acp=<level>`) right, or is it too broad?
   Should it name `pool::metrics` and the other custom targets instead?
2. **B:**
   - Is recording the owner link worth doing for the metrics alone?
   - With the owner revocation and the observer, is it worth more?
   - Which route: admission through the tags (supported, but permanent) or the direct write
     (undoable, but a hand write)?
3. **Strategy:** is "owner-linked, Spark-executed" the right place for the crew in the Buzz 1.0 world?
   Or should the crew stay deliberately outside the owner–agent model, as independent members, and
   accept the losses in §4?
4. **Economics:** should NIP-AM records become an input to the N2 ledger, which amends D-N16, or stay
   a cross-check only?
5. **Upstream:** is the closed-relay behaviour a defect worth reporting to block/buzz?
