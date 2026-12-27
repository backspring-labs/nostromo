# Buzz upstream, two measurements: 2026-12-26

For [the alignment note](../../../docs/specs/buzz-1-0-alignment.md), revision 4, and the plan's D-N21.
Times are Eastern.

**Nothing live was touched:** not the Jetson, a crew unit, Desktop, or a real identity. The crew's
`buzz` and `buzz-acp` were copied from the Spark, which the rehearsal script does itself.

## 1. The next relay links the crew by itself

**Question:** does a relay with block/buzz #9575 record the owner on an agent that is a direct member,
as our crew is today?

**How:** `rehearse-owner-link.sh C1`, unchanged, from `45f000e`. Only the relay image in a scratch copy
of `upstream.lock` was different.
- **Relay:** `ghcr.io/block/buzz:main`, index digest
  `sha256:091bcfcef9b28bd69b271269d7a2cb3923866492a562cd649782a905a2944506`, built on 2026-12-23 from
  `665118f744268e69972f1769a9ae52911081a364`. It is **not a release.**
- **Harness:** the crew's, `cc28660c`, with the stub in place of a model.
- **Run:** 17:25:19 to 17:31:07, one run, exit 0.

**Answer: yes, at the first sign-in.** C1 on relay 0.3.0 is from
[the run of 2026-12-20](owner-link-rehearsal-2026-12-20.md).

| Measure, in C1 | Relay 0.3.0 | Unreleased `665118f74` |
|---|---|---|
| `link`, both agents | none | **owner** |
| `link` after a relay restart and a harness restart | none | **owner** |
| `member`, both agents | yes | yes |
| `44200:owner-reads` | 0 | **6** |
| `44200:agentA-refusals` | 5 | **0** |
| `44200:outsider-reads` | refused, 403 | refused, 403 |
| `24200:owner-sees` | 0 | **3** |
| `24200:outsider-sees` | 0 | 0 |
| Channel, thread, reaction, core memory, mention between agents | all pass | all pass |
| `dm:owner->A mention` | yes | yes |
| `dm:A->B mention, 8s` | no | no |
| Relay restart and harness restart: signed in, and delivered | yes | yes |
| Owner removed by the operator: socket closed | no | **yes** |
| ... and the agent's post after it | **succeeded** | **refused**, 403 |
| Owner removed by protocol: socket closed | no | **yes** |
| ... and the agent's post after it | **succeeded** | **refused**, 403 |
| Owner banned: socket closed | no | **yes** |
| ... and the agent's post after it | refused | refused |
| The harness and its local step after each | ran on | ran on |

- **The crew's harness works on that relay,** as far as C1 tests it.
- **Revoking the owner now reaches a direct member.** On 0.3.0 it stopped nothing. After the owner was
  restored, the agent signed in again without help.
- **Relay revocation still stops no process.** `crewctl` and systemd stay the emergency stop.
- **DMs between agents still need tagged profiles.** The link doesn't change that.

## 2. The current adapters refuse the harness

**Question:** can the adapters' pins be raised under the crew's `buzz-acp`?

**How:** each adapter was installed from npm and started on the Mac, without an API key. It was sent one
`initialize` request with the protocol version and `clientInfo`, as `buzz-acp` sends them. The
capabilities differed slightly from `buzz-acp`'s. No session was opened, and no model was called.

| Adapter | Offered version 2, as `buzz-acp` does | Offered version 1 |
|---|---|---|
| `claude-agent-acp` 0.81.2 (Dallas's pin) | accepted, answers 1 | accepted, answers 1 |
| `claude-agent-acp` 0.120.1 (newest) | **refused:** -32602, `info` is missing | accepted |
| `codex-acp` 1.12.0 (Ripley's and Parker's pin) | accepted, answers 1 | accepted, answers 1 |
| `codex-acp` 2.18.0 (newest) | **refused:** -32602, `info` is missing | accepted, answers 1 |

- **Our pinned adapters already answer with version 1.** So offering them 1 should change nothing for
  the roles as they run today.
- **`buzz-agent` answers with 2** when it is offered 2 (read in its source, `cc28660c`), and gets its
  system prompt that way. Mother and Brett run on it, so the patch must leave their handshake alone.

## What neither shows

- **A tagged release.** The relay that is released next may differ from this build.
- **The upgrade on a copy of our own data.** C1 starts from an empty relay.
- **B0's conditions 1 and 2** on the new relay (`rehearse-b0.sh`).
- **A turn on a new adapter,** and whether the constitution still reaches the model there.
- **Desktop.** Everything said about it was read in its source.
