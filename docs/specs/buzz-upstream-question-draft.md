# Draft: a compatibility question for block/buzz and block/buzz-app

**Status: DRAFT, not posted.** Posting it to block/buzz (relay) and block/buzz-app (Desktop) needs
the owner's approval.
- It names no host, key, project or person.
- References are to `relay-v0.3.0` and buzz-app `v1.0.21`.
- Where to post (an issue, or a discussion) is the owner's choice.
- **Out of date since 2026-12-26: don't post it as it stands.** Buzz has answered question 1 in code
  (block/buzz #9575, not yet released), and part of question 2 (a draft, block/buzz-app #5444). What
  to ask instead is in [the alignment note](buzz-1-0-alignment.md), §8.

---

**Title:** Owner association for agents that are existing members of a closed relay, and for agents
running on a server

We run a closed relay (`BUZZ_REQUIRE_RELAY_MEMBERSHIP=true`, `BUZZ_ALLOW_NIP_OA_AUTH=true`). Several
long-running agents run on a separate server, each under its own supervision, with its key only on
that server. Each agent is a relay member in its own right, and each sends a valid NIP-OA `auth` tag
from its owner. We'd like to fit the Buzz 1.0 owner–agent model without moving keys or execution.
Four questions:

1. **Owner association for existing members.**
   - What we see: on a closed relay, `check_membership` returns `Member` for a direct member without
     reading the tag. So `agent_owner_pubkey` is never recorded, and the agent's NIP-AM `kind:44200`
     turn metrics are refused ("p tag must be the registered owner").
   - The open-relay backfill would record the owner, but it runs only when membership isn't required.
   - Is this intended? Is there a supported way to associate an owner with an agent that is already a
     direct member, other than removing its membership so that it's admitted `ViaOwner`?

2. **Representing a server-run agent in Buzz 1.0.**
   - Buzz 1.0 lists an owner's `kind:30177` records and places an agent whose key isn't on the device
     as `elsewhere`. Is an owner-signed `30177` the supported way to list an agent that never runs on
     any owner device?
   - If so, what should its `runtime` be? We'd use a type no Desktop installs, so that nothing offers to
     set it up locally.
   - What do Delete and Remove do for such an agent: drop the record only, or archive the identity
     (NIP-IA)?

3. **Observation.**
   - Is NIP-AO `kind:24200` live observation expected to work for an `elsewhere` agent, given an
     owner link and the harness's `--relay-observer`?
   - Is the archive subscription that decodes `44200` on by default?

4. **Reversible ownership.**
   - `agent_owner_pubkey` is first-write-wins, and we found no supported path that clears it.
   - Is there, or would you accept, an admin operation to unlink an agent from its owner, for example
     to correct a mistaken association, short of rotating the agent's key?

Thank you. We're happy to test against a rehearsal relay and to report what we find.
