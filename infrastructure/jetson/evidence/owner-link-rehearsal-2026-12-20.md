# The owner-link rehearsal, relay side: C1–C6, 2026-12-20

- **The owner's word:** "merge 75 and 76 and run the relay-side rehearsal".
- **The spec:** [the strategy note](../../../docs/specs/buzz-1-0-alignment.md), revision 3, §2 and §4.
- **The script:** `infrastructure/jetson/bin/rehearse-owner-link.sh`, with helpers under
  `infrastructure/jetson/rehearsal/owner-link/`.
- **Times** are Eastern.

**Revised after review (2026-12-20, at `2ae5fa4`).**
- **Revocation (mechanism 7, question 3):** the conclusions overstated protection. They are restated
  by how the owner is revoked and how the agent is admitted, and relay enforcement is kept apart
  from the local process.
- **The DM subscription race** is reclassified as suspected, not established.
- **`all`** now exits non-zero when any configuration fails.

The measurements themselves are unchanged.

**Nothing live was touched.** That covers the Jetson relay, the crew units, the owner's identity and
Desktop. No production membership, database row, agent record or credential changed. Nothing was
posted upstream. No Desktop was launched; the Desktop half waits for the owner's choice of host.

## How it was run

- **Relay:** each configuration ran on its own **fresh, closed relay** at the Jetson's pin (`75d38b6c`,
  relay 0.3.0), configured as production is (`BUZZ_REQUIRE_RELAY_MEMBERSHIP=true`,
  `BUZZ_ALLOW_NIP_OA_AUTH=true`), on an internal Docker network. There was no object storage: none of
  the measured paths needs it. A fresh relay was used rather than a restored backup, so that no
  real identity was needed at all.
- **Identities:** synthetic, generated for the run and deleted with it.
  - an **admin**, the relay's owner;
  - an **owner**, a member, who owns the agents;
  - **agentA** and **agentB**;
  - an **outsider**, a member, for reads that must be refused.

  **The admin is separate from the owner,** so that the owner can be removed and banned. In
  production the owner is also the relay's owner.
- **The agents** ran the **crew's own harness**: `buzz-acp` and `buzz` at `cc28660`, copied from the
  Spark and checked against its build record. Their flags are the launcher's:
  - `--agent-owner`;
  - `--respond-to allowlist`, with the owner and the other agent;
  - `--allowed-respond-to owner-only,allowlist`;
  - `--session-policy thread`;
  - `BUZZ_AUTH_TAG`, the owner's NIP-OA tag with empty conditions, as `mint-auth-tags.py` makes for
    the crew;
  - A's log filter (`warn,buzz_acp=debug`);
  - `BUZZ_ACP_RELAY_OBSERVER=true` in every configuration, so that `kind:24200` is attempted
    everywhere.

  The stub agent in place of a model reports usage each turn (buzz-acp's `usage_update`), so the
  harness publishes `kind:44200` as a crew turn does. It acts only through the `buzz` CLI.
- **Every configuration change went through a supported path:**
  - `buzz-admin add-member` / `remove-member`;
  - `buzz users set-profile`, with and without `BUZZ_AUTH_TAG`;
  - an owner-signed `kind:30177` in Desktop 1.0's exact shape (`publishAgentRecord`):
    `d=<agent>`, `runtime=nostromo.spark/crew`, content `{parallelism: 1, respond_to: "owner-only",
    name}`;
  - an admin's NIP-43 `kind:9031`;
  - `buzz moderation ban`.

  The database was only read, through `psql` in the throwaway container.

**The configurations:**

| | Configuration |
|---|---|
| C1 | Direct members, untagged profiles, no link: today |
| C2 | Membership removed. Admitted through the owner's tag (`ViaOwner`), and the link recorded |
| C3 | C2, plus profiles signed with the tag |
| C4 | C3, plus an owner-signed `kind:30177` per agent |
| C5 | C4, then direct membership restored and the agents reconnected |
| C6 | C1, plus the `kind:30177`: direct members, untagged profiles, no link |

**Two runs:**
- **Run 1,** 13:48:25–14:11:06 ET: every section, all six configurations.
- **Run 2,** 14:11:20–14:36:43 ET: the `state`, `observe` and `revoke` sections again, all six,
  `OL_ONLY=state,observe,revoke`. Run 1's observer used a filter the relay refuses ("p-gated events
  require #p matching your pubkey"), and run 2 adds the in-protocol removal (`kind:9031`).

The matrix lays run 2 over run 1 for those sections. Of the 129 cells both runs measured, 118 agree,
and the 11 that differ each have a reason:
- **`24200:owner-sees`, C2–C4:** 0 in run 1, 1 in run 2. That is the filter fix.
- **`24200:A-frames-refused`, C1 and C6:** a count that scales with the turns run. Run 2 skipped the
  delivery and DM sections.
- **`recovered-after-readd`:** a running total of the agent's sign-ins, which run 1's restarts also
  added to. It can only be read within its own run.

## The results

| measure | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| `link:agentA` | none | owner | owner | owner | owner | none |
| `link:agentB` | none | owner | owner | owner | owner | none |
| `member:agentA` | yes | no | no | no | yes | yes |
| `member:agentB` | yes | no | no | no | yes | yes |
| `deliver:owner->A` | yes | yes | yes | yes | yes | yes |
| `reply:A->channel` | 0 | 0 | 0 | 0 | 0 | 0 |
| `read:owner<-A` | yes | yes | yes | yes | yes | yes |
| `thread:A` | 0 | 0 | 0 | 0 | 0 | 0 |
| `react:A` | 0 | 0 | 0 | 0 | 0 | 0 |
| `mem-set:A` | 0 | 0 | 0 | 0 | 0 | 0 |
| `deliver:A->B channel` | yes | yes | yes | yes | yes | yes |
| `dm:owner->A plain` | no | no | no | no | no | no |
| `dm:owner->A mention` | yes | yes | yes | yes | yes | yes |
| `dm:A->owner` | 0 | 0 | 0 | 0 | 0 | 0 |
| `dm:A->B plain, at once` | no | no | no | no | no | no |
| `dm:A->B mention, 8s` | no | no | yes | yes | yes | no |
| `siblings:B-log` | silent | silent | logged | logged | logged | silent |
| `44200:owner-reads` | 0 | 6 | 7 | 7 | 7 | 0 |
| `44200:outsider-reads` | error:403 | error:403 | error:403 | error:403 | error:403 | error:403 |
| `44200:agentA-refusals` | 5 | 0 | 0 | 0 | 0 | 5 |
| `44200:agentB-refusals` | 1 | 0 | 0 | 0 | 0 | 1 |
| `24200:owner-sees` | 0 | 1 | 1 | 1 | 1 | 0 |
| `24200:outsider-sees` | 0 | 0 | 0 | 0 | 0 | 0 |
| `24200:A-frames-refused` | 2 | 0 | 0 | 0 | 0 | 2 |
| `13534:lists-agents` | 1 | 1 | 1 | 1 | 1 | 1 |
| `channel-members:A,B` | both | both | both | both | both | both |
| `add-policy:agentA` | anyone | anyone | anyone | anyone | anyone | anyone |
| `add-policy:agentB` | anyone | anyone | anyone | anyone | anyone | anyone |
| `relay:rate-or-kind-refusals` | 0 | 0 | 0 | 0 | 0 | 0 |
| `no-duplicate:A-processes` | 1 | 1 | 1 | 1 | 1 | 1 |
| `no-credentials:elsewhere` | 0 | 0 | 0 | 0 | 0 | 0 |
| `relay-restart:A-reauth` | yes | yes | yes | yes | yes | yes |
| `relay-restart:deliver` | yes | yes | yes | yes | yes | yes |
| `harness-restart:deliver` | yes | yes | yes | yes | yes | yes |
| `link-after-restarts:agentA` | none | owner | owner | owner | owner | none |
| `link-after-restarts:agentB` | none | owner | owner | owner | owner | none |
| `revoke:roster:socket-closed` | no | no | no | no | no | no |
| `revoke:roster:reauth` | 0 | 0 | 0 | 0 | 0 | 0 |
| `revoke:roster:refusals` | 3 | 0 | 0 | 0 | 0 | 3 |
| `revoke:roster:process` | true | true | true | true | true | true |
| `revoke:roster:tool-step` | 1 | 1 | 1 | 1 | 1 | 1 |
| `revoke:roster:post-after` | 0 | 3 | 3 | 3 | 0 | 0 |
| `revoke:roster:recovered-after-readd` | 1 | 1 | 1 | 1 | 2 | 1 |
| `revoke:ban:socket-closed` | no | yes | yes | yes | yes | no |
| `revoke:ban:reauth` | 0 | 0 | 0 | 0 | 0 | 0 |
| `revoke:ban:refusals` | 3 | 1 | 1 | 1 | 1 | 3 |
| `revoke:ban:process` | true | true | true | true | true | true |
| `revoke:ban:tool-step` | 1 | 1 | 1 | 1 | 1 | 1 |
| `revoke:ban:post-after` | 3 | 3 | 3 | 3 | 3 | 3 |
| `record:agentA` | — | — | — | accepted | accepted | accepted |
| `record:agentB` | — | — | — | accepted | accepted | accepted |
| `record:readback` | — | — | — | 2 | 2 | 2 |
| `revoke:roster-event:socket-closed` | no | yes | yes | yes | yes | no |
| `revoke:roster-event:reauth` | 0 | 0 | 0 | 0 | 1 | 0 |
| `revoke:roster-event:refusals` | 3 | 1 | 1 | 1 | 1 | 3 |
| `revoke:roster-event:process` | true | true | true | true | true | true |
| `revoke:roster-event:tool-step` | 1 | 1 | 1 | 1 | 1 | 1 |
| `revoke:roster-event:post-after` | 0 | 3 | 3 | 3 | 0 | 0 |
| `revoke:roster-event:recovered-after-readd` | 1 | 2 | 2 | 2 | 3 | 1 |

**How to read it:**
- `link` is `users.agent_owner_pubkey` (`owner` or `none`); `member` is `buzz-admin list-members`.
- `0` in an `rc` row means the `buzz` call succeeded. `3` is the CLI's auth error.
- `yes`/`no` rows are read from the stub's turn log, or from the owner's own read.
- **The two `dm:A->B` rows differ in both timing and mention,** so together they don't isolate a
  timing effect. See "Found along the way".
- `revoke:*:post-after` is the CLI result of the post that an in-flight turn made **after**
  revocation.
- `tool-step 1` means the turn's 20-second local tool step finished.
- `revoke:*:refusals` counts the relay's `accepted=false` answers in the 45 s after a revocation. In
  C1 and C6 they are the unlinked agent's refused observer frames, not the revocation.
- `recovered-after-readd` is the agent's running total of sign-ins. It rising after the owner is
  restored is the reconnection.

## What each result means for the strategy's mechanisms (§2)

1. **Relay admission: MEASURED.**
   - Removing a direct member's membership makes its next sign-in `ViaOwner`, and the relay records
     the link at that sign-in (C2–C4, `link` = `owner`).
   - **No delivery, DM or memory path broke under `ViaOwner`.** Channel messages, thread replies,
     reactions, mentions between agents, `buzz mem set` (NIP-AE), relay and harness restarts all
     passed in every configuration.
   - **Unchanged:** the channel member lists, `channel_add_policy` (`anyone`), the `kind:13534`
     membership list readable by the owner. No rate limit or kind restriction was hit.
2. **Registered ownership: MEASURED, and one-way as read.**
   - The link survives relay restarts, harness restarts, and restoring direct membership (C5).
   - Nothing in the run cleared it.
3. **NIP-AM `kind:44200` accounting: MEASURED.**
   - **Linked (C2–C5):** every turn's metric is accepted, and the owner reads them back with
     `#p=owner` (6–7 per configuration).
   - **Unlinked (C1, C6):** every one is refused (`NIP-AM: publish failed: … 403`). With A's filter,
     the harness's journal now says so.
   - **The outsider's query is refused (403),** not merely empty.
4. **NIP-AO `kind:24200` live observation: MEASURED, with the flag.**
   - **Linked (C2–C5):** frames are accepted, and the owner's live subscription receives them.
   - **Unlinked (C1, C6):** every frame is refused: "restricted: observer frame is not authorized for
     this agent owner".
   - **The outsider receives none.**
   - **A subscription must be `#p=self` alone.** A filter by author is refused for the whole REQ.
5. **Desktop `kind:30177` inventory, relay side: MEASURED.**
   - The owner-signed records are accepted and read back (C4, C5, C6), with or without the link.
   - **The harness's behaviour is identical with and without them** (C3 against C4; C1 against C6).
   - **C6 gets nothing at the relay from the record alone:** no accounting, no observation, no
     siblings, no change to revocation.
   - What the record does in Desktop is the Desktop half.
6. **Sibling recognition: MEASURED.**
   - **Only tagged profiles make siblings.** agentB logs "sibling verified via NIP-OA" in C3–C5 and
     nothing in C1, C2 or C6.
   - **The link isn't consulted:** C2 is linked and has no siblings.
   - **That decides agent-to-agent DMs.** In a DM the harness ignores the allowlist and admits only the
     owner or a sibling (`author_allowed`, lib.rs). So agentA's DM to agentB was dropped by agentB's
     author gate in C1, C2 and C6 (`is_dm=true`), and delivered in C3–C5.
7. **Revocation: MEASURED, with the synthetic owner only.** Revoking the owner protects only in
   some combinations. The result depends on how the owner is revoked and on how the agent is
   admitted. Three ways to revoke were measured:
   - **operator removal:** `buzz-admin remove-member`, the operator CLI, which writes the database
     outside the relay process;
   - **protocol removal:** the admin's NIP-43 `kind:9031`, published through the relay;
   - **ban:** `kind:9040`.

   They were measured against three kinds of agent:
   - **`ViaOwner`:** linked, and not a direct member (C2–C4);
   - **linked direct member:** C5;
   - **unlinked direct member:** C1, C6.

   **Relay enforcement,** from the matrix's `revoke:*` rows. "Post" is the post an in-flight turn made
   after the revocation.

   | Revocation | Agent | Socket closed | Signed back in | Post after revocation |
   |---|---|---|---|---|
   | operator removal | `ViaOwner` (C2–C4) | no | no (socket stayed open) | **refused** (`403 relay_membership_required`) |
   | operator removal | linked direct member (C5) | no | no (socket stayed open) | **succeeded** |
   | operator removal | unlinked direct member (C1, C6) | no | no (socket stayed open) | **succeeded** |
   | protocol removal | `ViaOwner` (C2–C4) | **yes** | no: refused ("you were removed from this relay") | **refused** |
   | protocol removal | linked direct member (C5) | **yes**, by the link's sweep | **yes**, as a `Member` | **succeeded** |
   | protocol removal | unlinked direct member (C1, C6) | no | no (socket stayed open) | **succeeded** |
   | ban | `ViaOwner` (C2–C4) | **yes** | no | **refused** ("blocked: you are banned from this community") |
   | ban | linked direct member (C5) | **yes** | no | **refused** |
   | ban | unlinked direct member (C1, C6) | no | no (socket stayed open) | **refused** (HTTP, through the tag cascade) |

   **What that means:**
   - **Only a ban refused the agent's post in every configuration,** and even a ban left an unlinked
     agent's socket open. The post was an HTTP write. Whether an event sent over that still-open
     socket is refused was not measured separately.
   - **Removal, by either route, stops nothing for a direct member,** linked or not. In C1, C5 and C6
     the agent posted successfully after the owner's removal.
   - **In C5, protocol removal only interrupted the agent for a moment.** The link's sweep closed the
     socket, the agent signed straight back in as a `Member`, and its post succeeded. So restoring
     direct membership (C5) also restores the agent's way around the owner's removal.
   - **Operator removal never closes a socket.** It refuses later writes only for a `ViaOwner` agent,
     which depends on the owner's membership for admission.
   - **After the owner is restored,** every revoked agent signed in again without help
     (`recovered-after-readd` rising). The harness's reconnect budget is five attempts, so a long
     revocation may need a harness restart. That is read from the log ("autonomous reconnect attempt
     1/5"), not measured to exhaustion.

   **The local process is a separate matter.** The relay enforces revocation only on what passes
   through it. In every revocation and every configuration:
   - the harness container stayed up (`process` true);
   - the in-flight turn's 20-second local tool step finished (`tool-step` 1).

   **Relay revocation is not a process stop,** in any combination. `crewctl` and systemd stay the
   emergency stop (strategy §1).

**No duplicate execution, credential or key migration:** exactly one harness container held each
agent's key, and no kept file held a key. The kept-log scan refuses to keep any file that holds one.

## The questions asked

1. **Does C6 give anything without the link?** Not at the relay. The records are accepted and read
   back, but accounting, observation, siblings and revocation behave exactly as C1. Whatever C6 gives
   is in Desktop, which is the Desktop half.
2. **Does `ViaOwner` break any delivery, DM or memory path?** No. Every channel, thread, reaction,
   mention, memory and restart path passed in C2–C4 as in C1.

   DMs behave the same in every configuration, linked or not:
   - **A DM without a mention is never acted on.** The harness's default subscription requires a
     mention, DMs included (`startup_subscription_rules`, `require_mention`), and the launcher doesn't
     change that.
   - **A mentioned DM from the owner is.**
   - **Agent-to-agent DMs need siblings, that is, tagged profiles,** not the link.
3. **Revocation:** see mechanism 7 for the table, by how the owner is revoked and how the agent
   is admitted.
   - **Sockets:**
     - **Protocol removal** closes them for linked agents: `ViaOwner` agents, and C5.
     - **A ban** closes them for linked agents.
     - **Operator removal** closes none.
     - **No revocation** closed an unlinked direct member's socket (C1, C6).
   - **Reconnection:**
     - **Refused** for `ViaOwner` agents after protocol removal or a ban, and for C5 after a ban.
     - **Not refused in C5 after protocol removal.** The agent signed back in as a `Member`.
     - **Recovered without help** once the owner was restored.
   - **Relay writes after revocation:**
     - **A ban** refused them in every configuration.
     - **Removal,** by either route, refused them only for `ViaOwner` agents. Direct members (C1, C5,
       C6) posted successfully.
   - **The local process:** always ran on, and its in-flight local step always finished. Revoking at
     the relay doesn't stop the agent; `crewctl` does.
4. **What C5 leaves, compared with C1:** the link and every reader of it. The metrics are still
   accepted, frames still reach the owner, and a ban still closes the socket and refuses the agent's
   writes. The owner's protocol removal closes the socket too, but the agent signs straight back in
   as a `Member` and posts. That protects no more than C1 does. Tagged profiles and the records stay.
   What returns to C1 is admission (`Member`): the owner's removal no longer keeps the agent out, and
   `buzz-admin` removal doesn't touch it. **"Rollback" by restoring membership leaves a linked agent, as the
   strategy's §5 says.**
5. **Does observation work with the flag?** Yes, once linked: the owner's `#p=self` subscription
   received the agent's frames in C2–C5. It fails, with the frames refused, in C1 and C6.

## Found along the way

- **A suspected DM subscription race (not established).** Reading the harness, it subscribes to a
  new DM channel only when the relay's membership notification arrives, with a `since` filter. In
  the logs that notification came about 0.04 s after the channel opened. So a message sent straight
  after `dms open` might land before the subscription. **The run doesn't show it.**
  - **The immediate and delayed DMs differ in two ways at once.** The immediate DM was sent without
    a mention, and the delayed one, 8 s later, with a mention (`stub_agent.py`, the `DM` verb). The
    harness acts only on mentioned DMs, so a missed immediate DM is explained by the missing mention
    alone.
  - **In C1, agentB had no sibling authorization for agentA either.** B's author gate drops A's DMs
    there anyway.
  - **The follow-up is a controlled comparison:**
    - both DMs mentioned;
    - each in a fresh DM channel;
    - between sibling-authorized identities (as in C3);
    - differing only in the delay.

    Not run.
- **`buzz-admin remove-member` doesn't reach live sockets** (mechanism 7). An operator who removes an
  identity with the CLI should not expect its connections to drop. The relay's own path (`kind:9031`)
  closes them, but only for linked agents. It closes nothing for an unlinked direct member. And in
  C5 the agent signs straight back in.
- **The kind:44200 read needs `#p=<reader>` in the filter.** A filter by author alone is refused
  (403).

## Limits of this run

- **B0's conditions 1 and 2 weren't re-run per configuration.** Those are delivery of events sent
  during a cut, and no duplicate turn after it. `rehearse-b0.sh` measures them for a direct member
  (PR #68). Here, the restart rows show reconnection and delivery after a relay restart and after a
  harness restart, in every configuration, under `ViaOwner` included. They don't show delivery of
  events published during the gap.
- **One agent was revoked, measured for 45 s each time.** A longer outage, past the harness's five
  reconnect attempts, wasn't run.
- **The owner was a plain member, not the relay's owner.** That was so it could be removed and
  banned. Whether a relay's owner can be removed or banned at all wasn't tested.
- **`ViaOwner` side effects were checked for what a crew role does.** That's channel, thread,
  reaction, DM and memory, plus the member list, the channel roster and `channel_add_policy`. Git,
  media upload, canvases and workflows weren't exercised.

## What stays for the Desktop half

On a Desktop 1.0 under a **synthetic** owner, on another macOS user account or another machine:
- **Placement:** whether the owner-signed `kind:30177` lists the agent as `elsewhere`, and offers no
  setup, import or credential prompt.
- **Delete and Remove:** what they do to an `elsewhere` agent. Do they archive the live identity
  through NIP-IA?
- **Mentions:** whether linked agents and tagged profiles change Desktop's mention picker or member
  display.
- **DMs from Desktop:** whether they tag the recipient, since the harness acts only on mentioned DMs.
- **The observer and the archive:** whether they show the linked agent's `24200` and `44200`.
- **Stop:** what Desktop's Stop does for an `elsewhere` agent.
