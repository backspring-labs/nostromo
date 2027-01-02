# Implementation Deviation Log

Every meaningful deviation between Platform Spec, Bootstrap Plan, and what tooling actually allows is recorded here (Bootstrap Plan §29). Only a true architecture contradiction revises the specification; everything else is logged and, where needed, approved.

## Entry template

```text
ID:                    DEV-NNN
Date:
Spec/plan reference:
Expected:
Actual tooling constraint:
Chosen workaround:
Security/cost impact:
Temporary or permanent:
Owner approval:
Revisit trigger:
```

## Entries

```text
ID:                    DEV-001
Date:                  2026-09-08
Spec/plan reference:   Platform Spec §20; Bootstrap Plan §9.6
Expected:              wss:// on nano.tailc69e7d.ts.net with Tailscale Serve terminating TLS
Actual tooling constraint: HTTPS certificates are not enabled for the tailnet (CertDomains null), and
                       tailscale serve needs root or the operator setting, which needs sudo; sudo on the
                       Jetson prompts for a password that this session cannot supply.
Chosen workaround:     Relay published on ws://nano.tailc69e7d.ts.net:3000, bound to the Tailscale address
                       and loopback only. Plan §9.6 allows a private ws:// bootstrap.
Security/cost impact:  Traffic between tailnet nodes is already WireGuard-encrypted; nothing is reachable
                       from the LAN or the public Internet. No cost.
Temporary or permanent: Temporary.
Owner approval:        Recorded for review; the two owner actions are listed in infrastructure/jetson/README.md, "TLS".
Revisit trigger:       HTTPS certificates enabled and operator set; then Serve plus the five buzz.env lines.
Resolved:              2026-09-08, same day. Owner enabled HTTPS certificates and set the operator; Serve
                       terminates TLS on 443 (tailnet only), buzz.env advertises wss://, and the plaintext
                       tailnet binding was removed. Kept for the record.
```

```text
ID:                    DEV-002
Date:                  2026-09-08
Spec/plan reference:   Bootstrap Plan §9.5 (owner pubkey listed as a WP-2 input); owner-identity hold of 2026-09-07
Expected:              RELAY_OWNER_PUBKEY set to the owner's real pubkey
Actual tooling constraint: buzz-relay at c045321a refuses to start in closed mode without RELAY_OWNER_PUBKEY
                       (crates/buzz-relay/src/main.rs, "RELAY_OWNER_PUBKEY required when
                       BUZZ_REQUIRE_RELAY_MEMBERSHIP=true"), and the owner keypair is on hold until WP-3.
Chosen workaround:     A placeholder owner pubkey generated on the Jetson with buzz-admin generate-key, its
                       secret discarded at generation. Recorded in buzz.env and owner.placeholder.pubkey.
Security/cost impact:  Nobody can administer the relay until WP-3; the relay is closed and inert. Opening the
                       relay instead was rejected. The swap procedure is in infrastructure/jetson/README.md,
                       "Owner identity": the relay demotes the placeholder to admin, then it is removed.
Temporary or permanent: Temporary.
Owner approval:        Recorded for review.
Revisit trigger:       WP-3 mints the owner keypair.
Resolved:              2026-09-13. RELAY_OWNER_PUBKEY is the owner's real identity
                       508cd1c7dbcddcc93b8168923cac49ef28bb02f0e60de549e44b01000d2bce5f, minted in Buzz
                       Desktop and authenticated over NIP-42. The swap went exactly as the procedure above
                       describes: on restart the relay promoted the owner and left the placeholder demoted to
                       admin, and buzz-admin remove-member removed it. The owner is now the sole member.
                       No data wipe was required — ownership is read from the environment at runtime, not
                       stored per community, so the communities table has no owner column to correct.
```

```text
ID:                    DEV-003
Date:                  2026-09-08
Spec/plan reference:   Bootstrap Plan §9.2, §9.3
Expected:              Use the upstream production bundle as shipped, overlays only
Actual tooling constraint: Upstream deploy/compose/run.sh hard-codes "-f compose.yml", so the Nostromo overlay
                       (port binding, env-file split, digest pins) cannot be loaded through it.
Chosen workaround:     infrastructure/jetson/bin/buzzctl wraps the same Compose invocations with both files and
                       both env files; run.sh is not deployed. compose.yml itself is fetched verbatim at the pin.
Security/cost impact:  None.
Temporary or permanent: Permanent unless upstream adds an overlay hook.
Owner approval:        Recorded for review.
Revisit trigger:       Upstream run.sh honours COMPOSE_FILE or an extra -f.
```

```text
ID:                    DEV-004
Date:                  2026-09-08
Spec/plan reference:   Bootstrap Plan §9.4
Expected:              A chosen NVMe-backed directory for durable state
Actual tooling constraint: Upstream Compose declares named Docker volumes; switching to bind mounts would fork
                       upstream semantics.
Chosen workaround:     Named volumes stay, under the Docker data root, which is already on the NVMe
                       (/mnt/ssd/docker/volumes/buzz-prod_buzz-*-data). probe.sh fails if any mountpoint
                       leaves /mnt/ssd. Backups tar the volumes (backup.sh).
Security/cost impact:  None.
Temporary or permanent: Permanent.
Owner approval:        Recorded for review.
Revisit trigger:       Upstream moves to bind mounts.
```

```text
ID:                    DEV-006
Date:                  2026-09-13
Spec/plan reference:   Bootstrap Plan §8.9; Operating Model §14, §45.4
Expected:              Four rulesets on squad-ops — a branch ruleset and a path ruleset per repo-writing
                       identity — so that "Ripley's namespace cannot carry implementation changes and
                       Parker's namespace cannot carry SIP changes" is enforced server-side.
Actual tooling constraint: GitHub refuses path restrictions on this repository, twice over. A branch-target
                       ruleset rejects the rule outright: `Invalid rule 'file_path_restriction'`. A
                       push-target ruleset, which is where that rule belongs, is refused with
                       `Source public repos cannot have push rules`. squad-ops is a public source
                       repository, so no path boundary of any kind is available to it.
Chosen workaround:     Branch-namespace rulesets only. `nostromo-parker-branches` and
                       `nostromo-ripley-branches` restrict creation, update and deletion on
                       `refs/heads/nostromo/<role>/**`, each bypassed by exactly one App. Probed with a
                       paired control: the role creates in its own namespace (201), the same role is
                       refused in the other's (422), and the owner is refused in a crew namespace (422).
Security/cost impact:  The half that is enforced is the more important half — attribution is guaranteed and
                       no agent can write into another's namespace or overwrite its work. The half that is
                       lost is role-scope containment within a namespace: nothing server-side stops Ripley
                       committing to `src/` on a Ripley branch. That returns to being a discipline, which
                       the record says drifts, and it is presently caught only by Dallas's review and by
                       the harness permission profile.
Temporary or permanent: Permanent while squad-ops is a public source repository.
Owner approval:        Recorded for review. The recommended remedy needs the owner's decision because it
                       changes squad-ops CI: a workflow that fails a pull request whose head branch is
                       `nostromo/<role>/**` and whose diff touches that role's forbidden paths, promoted to
                       a required status check. That converts the boundary back into a test, which is this
                       repository's own rule for anything discipline has been shown to miss, and it can
                       explain the violation where a ruleset can only reject a push. It passes trivially
                       for every non-crew pull request.
Revisit trigger:       The CI check landing; or squad-ops ceasing to be a public source repository; or
                       GitHub permitting push rules on public source repositories.
Status (2026-12-10):   The CI check landed, then was replaced by SquadOps's generic operator branch
                       checks (squad-ops #2975). The copy this repository staged is retired.
```

```text
ID:                    DEV-005
Date:                  2026-09-08
Spec/plan reference:   Bootstrap Plan §9.8, §20 completion probe ("Jetson reboot preserves state")
Expected:              A reboot as part of WP-2 evidence
Actual tooling constraint: Reboot needs sudo, which prompts for a password on the Jetson.
Chosen workaround:     Proved a relay container restart and a full stack stop/start with stable identity.
                       The reboot is an owner action; probe.sh after it closes the item.
Security/cost impact:  None.
Temporary or permanent: Temporary.
Owner approval:        Recorded for review.
Revisit trigger:       First owner-initiated reboot of the Jetson.
Resolved:              2026-09-08. Owner rebooted the nano; tailscaled started before Docker, all four
                       containers returned under the restart policy with no restarts of their own, Serve
                       persisted, relay identity and the single community row unchanged, probe.sh 14 PASS.
```

```text
ID:                    DEV-007
Date:                  2026-09-13
Spec/plan reference:   Bootstrap Plan §11.2 ("Clone the new private nostromo repo onto Spark")
Expected:              The crew account on the Spark clones backspring-labs/nostromo from GitHub.
Actual tooling constraint: Deploy keys are disabled organization-wide on backspring-labs. A read-only
                       deploy key was generated on the Spark and refused at registration:
                       "Deploy keys are disabled for this repository" (HTTP 422). The organization
                       setting is a sound posture and was not changed to work around this.
Chosen workaround:     The Jetson pattern, inverted. The Mac pushes to a bare repository in the crew
                       account's home and the crew account clones from there
                       (infrastructure/spark/bin/push-repo.sh). The crew account therefore holds the
                       manifests, personas and launch configuration it needs and no GitHub credential
                       whatsoever. The generated deploy key was deleted rather than left unused.
Security/cost impact:  Positive rather than neutral. The crew account cannot reach GitHub at all for
                       this repository, which is stronger than a read-only deploy key would have been.
                       The cost is that the Spark's copy advances only when the Mac pushes, so a stale
                       manifest is possible; the launcher should assert the commit it is running from.
Temporary or permanent: Temporary. Superseded when nostromo-mother and nostromo-lambert are registered
                       (Operating Model §45.4), both of which install on the nostromo repository and can
                       mint a scoped installation token the way the squad-ops roles already do.
Owner approval:        Recorded for review.
Revisit trigger:       Registration of an App installed on the nostromo repository; or the organization
                       enabling deploy keys.
Resolved:              2026-10-27. The repository is public, so the supervisor fetches GitHub main
                       anonymously and still holds no GitHub credential. push-repo.sh is retired:
                       the Spark deploys merged main as read-only releases (nostromo-release.py,
                       docs/runbooks/deployment.md), which also closes the stale-copy cost above.
```

```text
ID:                    DEV-008
Date:                  2026-09-13
Spec/plan reference:   Bootstrap Plan §11.10, §11.13 ("opencode acp starts as an ACP-compatible
                       stdio process"; "OpenCode->Ollama works independently")
Expected:              Both `opencode run` and `opencode acp` usable against the local Ollama provider.
Actual tooling constraint: `opencode run` (OpenCode 1.18.30, linux-arm64) succeeded twice and then hung
                       on every subsequent invocation, stopping after `message=init` and before session
                       creation, with no error at any log level. Ruled out: the flags (--print-logs,
                       --log-level, --pure all behave identically), the state directory (a fresh one
                       hangs the same way), a held SQLite lock (no process holds the database), a
                       respawn loop (one run id per invocation), Ollama health (HTTP 200, model
                       resident), and network reachability (models.dev and the npm registry both 200).
Chosen workaround:     None needed. `opencode run` is a convenience CLI and is not in the crew's path:
                       buzz-acp drives the harness over ACP. The ACP surface was probed end to end and
                       works -- initialize, session/new and session/prompt, with a real `read` tool call
                       and the correct answer, in under two seconds, three times consecutively. The
                       §11.13 gate is therefore met on the surface the design uses.
Security/cost impact:  None.
Temporary or permanent: Temporary, and low priority while ACP works.
Owner approval:        Recorded for review. Not worth further investigation unless a crew workflow turns
                       out to need the CLI.
Revisit trigger:       An OpenCode upgrade; or a crew workflow that needs `opencode run` rather than ACP.
```

```text
ID:                    DEV-009
Date:                  2026-09-17
Spec/plan reference:   Bootstrap Plan §8.10 (provider secret placement)
Expected:              One .env file per role on the Spark — ripley.env, parker.env, dallas.env —
                       each holding only that role's provider key and GitHub App key.
Actual tooling constraint: Not a tooling constraint. §8.10 was written when the crew shared one Unix
                       account, so a filename had to carry the role. Per-role accounts (WP-4) made the
                       ACCOUNT the namespace, and the Buzz key already follows that convention at
                       ~<role>/.config/nostromo/secrets/buzz.key.
Chosen workaround:     ~<role>/.config/nostromo/secrets/<provider>.key, mode 600, owned by the role.
                       So Dallas's Anthropic key is ~dallas/.config/nostromo/secrets/anthropic.key.
                       launch-role.sh asserts the file exists and is mode 600 before starting, and
                       reads it into the provider's standard environment variable at exec time.
Security/cost impact:  Stronger than the plan's shape. A .env in a shared location is readable by
                       whoever can read that location; a 600 file in a 700 home is unreadable by the
                       other six roles, which §13.5 proved by probe — Mother could not read Brett's key.
                       It also satisfies §8.10's actual requirement ("only each role's own credential
                       on its execution host") more directly, since no file contains two roles' data.
Temporary or permanent: Permanent.
Owner approval:        Pending.
Revisit trigger:       A harness that can only take a credential from a file path rather than an
                       environment variable, or any role needing two keys for one provider.
```

```
ID:                    DEV-010
Date:                  2026-09-18
Spec/plan reference:   Bootstrap Plan §13.9 (launcher), §8.4 (role containment)
Expected:              Every role runs inside whatever sandbox its harness provides, with the harness
                       default kept unless there is a reason to change it.
Actual tooling constraint: codex-acp's default mode (`agent`) runs a second approvals reviewer over
                       every exec — "Guardian Review" — and it denied `buzz messages send` on every
                       attempt across four configurations. From Guardian's side that is a correct
                       call: the command ships text to a remote host. It cannot know that publishing
                       to the crew's own relay is the only way the role is heard at all, and there is
                       no supported way to tell it. Measured, not assumed: setting
                       features.guardian_approval=false through CODEX_CONFIG did not reach the
                       feature layer, and neither did writing it to the role's ~/.codex/config.toml,
                       though `codex features list -c features.guardian_approval=false` flips the
                       effective state, so the flag itself is real. The `agent` mode's sandbox is
                       also networkAccess:false, and the relay is not on loopback — so even a
                       permitted publish had a second wall behind the first.
Chosen workaround:     `agent_mode: agent-full-access` in crew/manifest.yaml for ripley and parker.
                       That mode sets approvalsReviewer to never/user and sandbox to dangerFullAccess,
                       removing both walls. Recorded in the manifest rather than a systemd drop-in so
                       it sits with the rest of each role's boundary and survives a rebuild.
Security/cost impact:  Weaker than intended, and worth naming plainly: these two roles run with no
                       harness-level filesystem sandbox. What still contains them is what always
                       actually did — a dedicated Unix account with a 700 home, their own clone, a
                       GitHub App scoped to nostromo/<role>/* with no path to main, no sudo, no
                       polkit rights over any unit, and MemoryMax. The codex sandbox was a fourth
                       layer that, on this host, had never once functioned: Ubuntu 24.04's
                       apparmor_restrict_unprivileged_userns meant bubblewrap could not build a
                       sandbox at all until infrastructure/spark/apparmor/usr.bin.bwrap was installed.
                       The layer was nominal before this deviation and is explicit after it.
Temporary or permanent: Temporary.
Owner approval:        Granted 2026-09-18 after four measured attempts at the narrower fix.
Revisit trigger:       codex-acp exposing the approvals reviewer as configuration, an allowlist that
                       can admit one command, or a session-mode whose sandbox permits network. Any of
                       those puts ripley and parker back on `agent` by changing one manifest line.
                       Also revisit before ash is built: ash is the third codex-acp role in the
                       manifest and will hit the same wall on its first turn.
Restated:              2026-12-26, for D-N15 and the owner's ruling of 2026-12-25 (#126). It covers
                       editing, unit tests and pushing, in the role's own clone. It was never meant to
                       cover the integration suite, and doesn't need to: no role runs that suite. Its
                       result is read from SquadOps's CI, no crew account joins `docker`, and no test
                       runner of our own is built. docs/runbooks/workspace.md names the accounts and what
                       they can't reach.
                       2027-01-02, for D-N27: a role may also run that suite inside a test copy, once the
                       crew can open one. That is a virtual machine apart from the role's account, so this
                       deviation doesn't cover it, and the role still gets no Docker on the Spark.
```
