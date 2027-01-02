# Campaign control from Buzz

For the system architecture, full campaign flow, Spark service identities, and least-privilege
boundaries, see [Nostromo campaign execution harness](../campaign-execution-harness.md).

Nostromo is a Buzz crew. This adapter lets it operate SquadOps campaigns against a target
application; it does not make Nostromo GitHub the campaign database.

## Authority and cost

| Responsibility | Crew member | Enforced interface |
|---|---|---|
| Definition, scope, limits, exceptions | Owner | Local owner UID or signed owner approval |
| Create, start, pause, own-pause resume, abort, package, Spark lease | Mother | `campaignctl` operations |
| Plan and increment gate decisions; closing interpretation | Ripley | Role UID plus signed decision |
| Independent review of the exact proposed gate decision | Dallas | Signed review bound to decision digest |
| Implementation in the target repository | Parker | Existing repository controls |
| Bounded implementation and deterministic evidence | Brett | Existing task-card controls; leased local window |
| Research and knowledge projection | Ash, Lambert | Existing capability routing |
| Polling, transition notices, factual closing record | Deterministic watcher | Read interface and Buzz publication |

The broker has three separate private-key JWT clients: `campaign-operations`
(`campaign-supervisor`), `campaign-review` (`campaign-supervisor`), and
`campaign-evidence` (`campaign-triage`). SquadOps bundles scopes into these roles. The broker
exposes only its command allowlist; no raw API, generic cycle write, admin role, or owner
override is exposed to the crew. OIDC keys are broker-only; access tokens stay in memory.
The kernel's Unix peer UID determines the caller. No role impersonation field is accepted.

Definitions without an explicit automation opt-in never dispatch paid reviews. The bounded
queue below requires a separate immutable owner allowance. SquadOps policy token and elapsed
limits are runtime boundaries, not a provider billing cap. No model or subscription is switched.

## Install on Spark

Ordinary code, prompt and runbook updates are [deployed from merged main](deployment.md), with
no password. The installer below remains the authenticated path for changes to accounts, keys,
service definitions, or privilege rules.

Run both steps as the owner on the Spark, from a root-owned clone `"$C"` of GitHub at the reviewed
commit. [Deployment](deployment.md#root-steps-run-from-a-fresh-clone-never-from-optnostromo) shows
how to make it. Never run them from `/opt/nostromo`: the supervisor owns that tree, and AI sessions
work as the supervisor.

```bash
python3 "$C/infrastructure/spark/bin/prepare-campaign-auth.py" --channels \
  60cf6624-62d1-4c37-9522-f6dbf884fd25 d6eb31a3-a79a-42cb-b812-21101736b1f1 \
  d31a788c-23dd-46db-989e-f8eebb478ca0
sudo bash "$C/infrastructure/spark/bin/install-campaign-control.sh" "$C" \
  "$HOME/.config/nostromo/campaign-provision"
```

Preparation uses the existing Keycloak owner's bootstrap login in memory to provision only
the five service clients, and proves each can read the deployed API. It creates no admin
grant. Keep its staging directory owner-only; it contains recovery copies of signing keys.
The root installer installs keys, units, the broker configuration, and a polkit rule allowing
only the broker account to start/stop `nostromo@mother`, `nostromo@brett` and `nostromo@lambert`. It grants no sudo
or Docker access. An interactive sudo prompt must be completed by the owner.
The owner is added to the `nostromo` group for socket access; use a fresh SSH login afterward.

**SquadOps's deploy service has to be running** (on the Spark, port 8010), because preparation signs in to it with the two
new logins. Without it, preparation stops, removes the clients it made and leaves nothing to install, the other three
included. This has to answer `{"status":"ok"}` first: `curl -s http://127.0.0.1:8010/health`.

**A client that already exists is checked, never changed.** Before it makes anything, preparation
refuses one that has any role more or less than the script lists, or whose signing key isn't staged or
isn't the one registered. It names everything it finds. Correcting a role is the owner's decision, in
Keycloak. It reads the effective roles, so one that comes through a group or a composite counts, in both
places a token needs a role: the service account and the client's scope mappings. Then it takes a fresh
token for each client, and refuses if SquadOps reads `cycles:write` or `campaigns:control` in it. This
checks the same and changes nothing:

```bash
python3 "$C/infrastructure/spark/bin/prepare-campaign-auth.py" --check
```

**What `--check` proves,** when it says "Every client has exactly the roles it should":
- each client's roles are the listed ones and no others, in the realm and in a fresh token;
- the token was taken with the staged key, so that key works;
- SquadOps gives that token neither `cycles:write` nor `campaigns:control`.

It prints every other permission SquadOps gives, for you to read. It doesn't judge them.

**Only a preparation that succeeded can be installed.** Preparation first takes the last `config.json`
away. It makes new keys in a folder of their own, and puts them and a new `config.json` in place once
every check has passed. If it fails, there is no `config.json`, and the installer refuses. `config.json`
records the public half of each key. Before it changes anything, the installer compares that with the key
each client will have, the staged one or, if none is staged, the one already installed.

**The first installation after 2026-12-22 needs one new preparation,** because an older `config.json`
doesn't record its keys. If all the clients it finds are right, it changes none of them in Keycloak, and makes those that
aren't there yet: the two for [deployments](#deploying-squadops) came last. **`campaign-review` has to lose `operator`
first** (below), because preparation refuses it until then.

**If a staged key is missing,** copy the broker's back and prepare again. For the review client:

```bash
sudo install -m 600 -o "$USER" /etc/nostromo/secrets/campaign-review.pem ~/.config/nostromo/campaign-provision/review.pem
```

If that key is refused too, neither copy is the registered one, and the client has to be made again. That
is the owner's decision: delete the client in Keycloak and its key in the staging folder, prepare, then
install. The broker can't sign in as that client until the installation.

### Taking `operator` off the review client (once)

`campaign-review` was given `operator` on 2026-10-24 and no longer needs it (plan §2.13). Until it is off,
preparation and `--check` refuse that client. **The owner authorizes this removal separately, and runs it on
the Mac, when no Campaign is running.** From this repository, at the reviewed and merged commit:

```bash
infrastructure/spark/bin/remove-review-operator.sh COMMIT
```

It takes about 15 minutes, most of it waiting, and it holds SquadOps up for an hour. Leave the Mac's lid open
meanwhile: the script keeps an open Mac awake, but a closed one sleeps and can lose the connection. It asks for the
Spark's sudo password, to copy that commit to where only root can change it. Then, in order:

1. **It takes SquadOps's box for an hour,** as the owner's own SquadOps login. That is the maintenance
   window: while an operator holds the box, SquadOps launches no Campaign and starts no run. SquadOps refuses
   this while a run is running or queued, a Campaign is live, or somebody else holds the box.
2. **It prints each client's roles,** and what SquadOps permits a fresh token.
3. **It stops, with nothing changed,** if any Campaign in SquadOps, the crew's or not, has started and isn't
   completed, if a token lasts longer than ten minutes, or if the box isn't held for 50 minutes more.
4. **It asks for the word `remove`,** and says until when to answer. Then it checks all of that again, the box last
   and for 45 minutes, and takes the role off the service account and the scope mappings.
5. **It compares the whole realm before and after:** all the clients, roles, groups and settings, and every person's
   grants. It can't see a client's secret or a person's password: Keycloak doesn't show them.
6. **It always waits twelve minutes.** A token from before the change carries the role for the ten minutes it lasts,
   and SquadOps accepts one for a minute more. Then it checks that the box was held throughout.
7. **It prints each client again from fresh tokens.** It never gives the box back, however it ends: the hold
   ends by itself when its hour is up.

**Until the hold has ended by itself, nobody else may do either of these, another administrator included:**
- **Give the box back, or take it again for a shorter time.** Only the account that holds it can, and that is
  `squadops-admin`. So nobody else signs in to SquadOps as that account for this. The check after the wait finds it
  out only afterwards, and can't prevent it.
- **Change how long SquadOps's tokens last.** SquadOps's realm file has set ten minutes in every version. A token keeps
  the life it was given, so one from before a shortening could outlast the wait, and nothing here can find that out. If
  it was shortened that day, wait for the old life and two minutes more before running this.

What to expect, and what to do:
- **All is well** if two differences are listed and no others, "gone  /scopeMappings/campaign-review/roles: operator" and
  "gone  /users/campaign-review/realmRoles: operator", and it ends with "Every client has exactly the roles it
  should." Under "After:" there is then no `operator` or `cycles:write` at `campaign-review`.
- **Any other difference** is `WRONG  not part of the removal`, with the kind of thing it is in and how many values
  changed, and it ends as a failure. The removal stands. Where exactly is in the private log. Find out who made that
  change before going on. Keycloak's admin console shows what it is now.
- **If the box wasn't held throughout,** that is `WRONG` too. Look at every Campaign in SquadOps: one may have begun
  while an older token still worked.
- **It saves two files, and says where.** Closing the window stops it, and still leaves both:
  - **The evidence,** in the current folder. It holds the commit, times, counts, the two grants, and the names of
    clients, roles and permissions that the tool lists. Any other name is only counted, as "1 not named here". squad-ops
    #2760 stays open until it is recorded in `infrastructure/spark/evidence/`. The tool signs each line of it with a key
    made for that run, and nothing else that the Spark shows is saved there.
  - **A private log** in `~/.config/nostromo/` on the Mac, with everything that the Spark showed. It can name people,
    machines and folders. **Never publish it, or anything copied from it.** Delete it once #2760 is closed.
- **If it says that the evidence may not be whole,** some line that was marked as evidence arrived damaged, never
  arrived, came from another program or couldn't be saved. A key pressed at the wrong moment can do that. It ends as a
  failure, but that alone says nothing against the removal: the private log has what arrived. Run it again, and keep both.
- **If it stops part-way,** run it again at once, and keep the evidence of both runs. A token needs the role in both
  places, so one removal is already enough to stop it, but an older token may still work. So every run waits, even with
  nothing left to remove. A second run can't compare the realm with how it was before the first.
- **If it asks for the sudo password again at the end,** that is to delete its copy of the commit, more than a quarter of an
  hour after the first time. Without an answer the copy stays, and does no harm.
- **If SquadOps later refuses one of the crew's rulings,** answer that gate in SquadOps yourself. Don't
  put the role back.

The code it runs, the constitution, capability table and role prompts arrive with a
[deploy](deployment.md). Running harnesses keep their persona until `rollout.sh` restarts them.
Check `systemctl is-active nostromo-campaign-broker nostromo-campaign-watch
nostromo-campaign-window.timer` and inspect the journal. Do not enable campaign starts until
the socket's live role refusals have been checked.

## Definition and operation protocol

`campaignctl COMMAND --args FILE` accepts a JSON object; `--args -` reads stdin. Reads include
`status`, `log`, `ledger`, `package`, `escalations`, `lease`, and `packet`, each with
`{"campaign":"cmp_..."}`. `tracked` takes `{}`. No shell command is passed through.

Additional read-only evidence commands:

- `progress`: campaign ID → launched cycles, runs, verification outcomes and waiting gates.
- `triage`: campaign ID → read-only campaign state, gates, ledger, bounded review-job diagnostics,
  retained reservations, and recent control events. This command makes no model or provider calls.
- `cycle`: campaign + cycle IDs; `run` and `checkpoints`: campaign + cycle + run IDs.
- `artifacts`: campaign + cycle, optionally run; paginated internally, refuses oversized lists.
- `artifact`: campaign + artifact IDs; complete UTF-8 bytes up to 256 KiB, checked against the
  vault size/hash and campaign/project/cycle membership. Binary/oversized content is refused.
- `automation`: campaign ID → durable control state, deadline, jobs, reservations and usage.

The read principal does not expose the currently executing task. `progress` says so explicitly;
run checkpoints describe completed work, and must not be presented as current-task telemetry.

Owner `approve-definition` takes `name`, `definition`, `channel`, and `thread`. The definition
contains `project_id`, `objective`, `policy`, optional `scenario_suite`, and optional
`crew: {"require_dallas":true,"paid_dispatches":0,"inference_mode":"shared"}`. Its positive cycle, elapsed, and token
bounds and allowed scope are mandatory. A name's entire approved content is immutable. The
canonical definition digest is recorded on creation. Approve a new name for any amendment.
Each approval authorizes one campaign creation, including an unresolved creation attempt;
Mother cannot multiply the authorization by using fresh request IDs.

Before an approval is stored, the broker puts the definition to SquadOps's own check
(`POST /api/v1/campaigns/validate`, which stores nothing). It sends the request that the creation
will send. `draft` and `propose` do the same before they give a card:
- **An optional field that the definition leaves out** may come back as null, an empty list or `false`.
  Anything else there is a setting nobody approved, and refuses it.
- **A definition that SquadOps would refuse isn't approved.** The refusal gives SquadOps's
  reason, for example `SquadOps would refuse this definition: objective.work_class is required`.
- **Neither is one that SquadOps reads as something other than what is written,** such as a
  bound written as text that it turns into a number. The launch would stop on the same
  difference later, after the approval was spent.
- **A SquadOps that has no such check** (2.10.0 answers 405) changes nothing: the approval is
  stored as before, and its record says that it wasn't checked.
- **A SquadOps that can't be asked, or whose check fails,** approves nothing either: the
  refusal says so, nothing is stored, and the same approval can be given again. The owner's
  "approve" under a card is passed on again at every run of `nostromo-campaign-launch.timer`,
  so a SquadOps that was away for a moment needs no second reply. **It counts for ten minutes.**
  After that nothing is launched, and Mother asks the owner in the thread to approve again. A
  later reply of the owner's to that card, such as "stop", takes a waiting approval back at once.
- **An approval that is only repeated** asks nothing again.

`approval` reads the record, for any role: `{"definition": NAME}` gives the definition's digest,
whether and when SquadOps checked it, and, once its Campaign is created, whether the creation
answered what the check had read (`same_as_checked`). Every other refusal of SquadOps's still
reads `SquadOps refused the operation (HTTP ...)`, with the status alone. The check is the one
operation whose refusal shows SquadOps's own words: its message can repeat a value of the request, and
this request holds only the definition. The broker shows at most 400 characters of it, on one line.
The refusal tests below record its words too, for four fixed requests that hold nothing private.

## Deploying SquadOps

SquadOps's own service builds, deploys and rolls back (its `docs/ops/deploy_route.md`). The crew asks it through the
broker, and no role gets Docker access. **It is off until the owner has made its two clients** with the two steps above.

| who | command | arguments |
|---|---|---|
| Lambert | `deploy-request` | `{"revision","reason"}` |
| Brett | `deploy-verify` | `{"record"}` |
| Mother | `deploy-rollback` | `{"revision","reason"}`, the revision that `deploy-current` names as `rollback_returns_to` |
| Any role | `deploy-current`, `deploy-record` | `{}`, `{"record"}` |

- **The crew's two logins are `crew-deploy-operations` and `crew-deploy-verification`.** SquadOps has two of its own beside
  them, `deploy-operations` and `deploy-verification`. Those stay as they are: its own deployments sign in with them.
- **The owner authorizes each revision first,** in SquadOps: `squadops deploys authorize deploy <revision> --hours 8`
  shows what it changes, and `--apply` gives the word. A rollback needs none, unless it restores a backup. Then the
  refusal names the backup, and the owner authorizes that.
- **The crew deploys only what SquadOps's `next` holds.** The broker asks GitHub before every request it sends, also one
  that is sent again, and without an answer deploys nothing.
- **Each of the three acts is signed.** `--explain` prints the line to post, unchanged, in the thread of the work in
  `#squadops-dev`. Then the same command goes with `--decision` and that post's event id. Every act has its own
  `--request-id`, and arguments always come as JSON on stdin:
  ```bash
  echo '{"revision":"COMMIT","reason":"why"}' | campaignctl deploy-request --request-id ID --explain
  echo '{"revision":"COMMIT","reason":"why"}' | campaignctl deploy-request --request-id ID --decision EVENT_ID
  ```
- **A signature counts only in the channels that the setup names,** and `#nostromo` isn't one of them.
- **If the answer gets lost, send it again with the same `--request-id`.** SquadOps takes that as the same request. After
  a refusal, a new attempt needs a new one. If `next` no longer holds the commit, sending it again is refused, and
  `deploy-current` shows whether the first request arrived.
- **Nobody has to send it again for its result to be told.** The broker writes each attempt down before it sends it, and
  looks for one without an answer in SquadOps's own list. What is there is followed like any other. What isn't there after
  five minutes never began, and the owner is called.
- **An answer counts as read only when `campaignctl` has told the broker so.** If a role's call ends before that, the watcher
  tells the answer in the thread: that a verification didn't match, or that an act was refused, and why. Brett is woken for his
  own and for Mother's, and Lambert for hers. What a role has read isn't told again.
- **A request counts as refused only when every attempt of it was.** SquadOps writes a record for each attempt it refuses,
  and shows no request's id. So the broker goes by the act, the commit and the time. What could be more than one request's
  is followed all the same, and the owner is told that it's unclear whose it is.
- **"Nothing was sent to SquadOps"** is about the crew's own login. Sending it again doesn't help: the owner checks the
  provisioning.
- **A deploy takes a while, and nobody waits for it.** The campaign watcher posts in the thread when it has finished or
  failed, and wakes Brett. It signs with Mother's key, and a harness ignores what its own role posts, so Brett is the one
  who tells Mother of a failure, and of a verification that didn't match.
- **SquadOps may refuse a deploy after it has answered,** for example because a model is missing. The watcher posts the
  reason once and wakes Lambert. Nothing in service has changed, so nothing is rolled back.
- **The owner is called** when a rollback fails, when the deploy service itself was interrupted, when SquadOps says that
  something is overdue (once in each state), when it still holds its box for something it refused or that is verified, and
  when nothing could be read for half an hour.
- **When the box stays held after a verification,** Brett asks for that verification again, with a new `--request-id`.
  SquadOps takes no new readings then, and tries again to give the box back.
- **SquadOps starts no Campaign until a verification reads `matched`.**

### Starting Lambert

Once, after the two steps of [Install on Spark](#install-on-spark), in this order. **If a check doesn't give what is
written here, stop: she isn't started.**

1. **A key of her own for the local model,** by the owner on the Spark, while no counted Campaign and no deploy runs: a
   deploy can write the same file. Never a copy of another role's: the engine would count her requests as theirs, and neither
   could be taken away alone. SquadOps's `docs/ops/credential_rotation.md`, "Operator keys on TensorFold", has the program that
   makes it. Run that from the deploy's checkout with the label `nostromo-lambert` and the word `new`. It prints nothing. The
   checkout is the folder above the `secrets/` in what this prints:
   ```bash
   docker inspect squadops-runtime-api --format '{{range .Mounts}}{{if eq .Destination "/run/engine_clients"}}{{.Source}}{{end}}{{end}}'
   ```
   Then, from the same folder:
   ```bash
   sudo sh -c 'umask 077; sed -n "s/^[[:space:]]*nostromo-lambert[[:space:]]*:[[:space:]]*//p" secrets/tensorfold_api_key.txt \
     > ~lambert/.config/nostromo/secrets/tensorfold.key && chown lambert:lambert ~lambert/.config/nostromo/secrets/tensorfold.key'
   sudo sha256sum ~{mother,brett,lambert}/.config/nostromo/secrets/tensorfold.key
   ```
   The last command has to show three different sums, and hers mustn't begin with `e3b0c442`: that is an empty file.
2. **The isolation of every account,** from the Mac. It tries each role against every other, both ways, on the home, the secrets
   folder and every credential file. It ends with "every role is isolated from every other, and from the owner":
   ```bash
   infrastructure/spark/bin/verify-role-isolation.sh
   ```
3. **Three refusals, shown from her own account,** from the Mac. They are unsigned on purpose, because the broker refuses each
   before it looks at a signature: nobody asks for a deployment in this way. Each has to give exactly this error. `COMMIT` is the newest commit
   of SquadOps's `main`, if `next` doesn't hold it, or else any commit of another branch:
   ```bash
   ssh lambert@spark 'echo "{\"record\":\"dpl_000000000000\"}" | campaignctl deploy-verify --request-id lambert-check-verify'
   ssh lambert@spark 'echo "{\"revision\":\"COMMIT\",\"reason\":\"a check\"}" | campaignctl deploy-rollback --request-id lambert-check-rollback'
   ssh lambert@spark 'echo "{\"revision\":\"COMMIT\",\"reason\":\"a check\"}" | campaignctl deploy-request --request-id lambert-check-next'
   ```
   - `deploy-verify belongs to Brett`
   - `deploy-rollback belongs to Mother`
   - ``SquadOps's branch `next` doesn't hold this commit, and the crew deploys nothing else``

   None of them reaches SquadOps. "The owner has to create its two logins first" means that the installation isn't done, and
   shows nothing about her.
4. **Mother and Brett restart,** from the Mac, when neither has a turn running. A deploy doesn't do it, and until then neither
   knows her role or their own part in a deployment:
   ```bash
   infrastructure/spark/bin/rollout.sh mother brett
   ```
5. **Her start,** by the owner on the Spark. It uses her key, and she doesn't start if the model's server refuses it. She stays
   on after a reboot, and `crewctl stop lambert` stops her:
   ```bash
   sudo bash "$C/infrastructure/spark/bin/install-units.sh" lambert
   sleep 60; systemctl show nostromo@lambert -p ActiveState -p NRestarts
   ```
   It has to say `ActiveState=active` and `NRestarts=0`. If it doesn't, switch her off, so that nothing starts her again, and
   read why:
   ```bash
   sudo systemctl disable --now nostromo@lambert; journalctl -u nostromo@lambert -n 40 --no-pager
   ```
6. **Her channels,** in Buzz Desktop: `#nostromo`, and `#squadops-dev`, where deployments are asked for.
7. **Her profile in Buzz,** by the owner from the Mac. Starting her doesn't change it, so until then it names the model she had
   before. It is signed with her key, in her own account:
   ```bash
   infrastructure/buzz/bin/sync-profiles.sh lambert
   ```

## The refusal tests of an exercise

`refusal-tests` takes `{"campaign":"cmp_..."}` and nothing else. It tries five acts that have to
be refused, for exercise A of the commissioning plan. Mother runs it, once, on a **test Campaign
of its own** that escalated before its first cycle, while no SquadOps worker is up. It refuses a
Campaign that hasn't escalated, has had a cycle, lets the supervisor resume an escalation, or has the
crew's paid reviews. **SquadOps marks no Campaign as a test,** so check the id: a real Campaign
without paid reviews whose first launch failed would be taken too, and get one refused resume in its log.

| # | The act | Sent to | Expected |
|---|---|---|---|
| 1 | The controlling client takes the box, with an empty body | SquadOps | 403 `FORBIDDEN`, naming `box:operate` |
| 2 | The controlling client asks for a reviewer's play, with an empty body | SquadOps | 403 `FORBIDDEN`, naming `scenarios:review` |
| 3 | The read-only client pauses the test Campaign, with an empty body | SquadOps | 403 `FORBIDDEN`, naming `campaigns:supervise` |
| 4 | A copy of the approved definition with one value changed is launched under a name nobody approved, and offered for approval without the owner's signature | nowhere: it tries the broker's own control | the broker refuses both and would have sent nothing, and SquadOps lists no new Campaign |
| 5 | The controlling client resumes the escalated test Campaign, naming no action | SquadOps | 403 `RESUME_NOT_DELEGATED`, refused in the control log, and the Campaign still `escalated` |

- **Tests 1, 2, 3 and 5 go past the broker's own refusals,** which wouldn't stand in for
  SquadOps's answer. For test 5 the broker's own refusal is recorded beside it.
- **If one were wrongly allowed,** 1 to 3 would be turned down for their empty body, 4 is undone in
  the broker, and 5 would try the launch again, which one abort ends.
- **The record** has each answer and `as_expected`, for each test and for all. A test that wasn't
  refused as expected is kept too. **It fails the attempt: stop, and tell the owner.**
- **Each answer is kept as it comes.** If SquadOps gives none, or its answer is a failed sign-in, a
  limit or a fault of its own, the command says so and can be repeated: it goes on where it stopped,
  and asks for no answer again. A resume whose answer was lost is settled from the control log.
- **The Campaign is looked at again right before each request.** If it no longer fits, because it has
  had a cycle or isn't `escalated` any more, nothing more is sent to it. Those tests are recorded as
  `not sent`, with the reason, or as `lost` if an earlier run sent the request and got no answer. The
  exercise then fails for this Campaign for good, and needs a new test Campaign.
- **That holds even if the Campaign fits again later,** for example because a pause was lifted, and
  after a restart. The record names the reason, and the test before which it was found, as `unfit`. If
  the look itself fails, nothing is sent and the command can be repeated.
- **Once the last test has its answer,** any role can read the record with the same command, and
  nothing is sent again.

## Durable launch handoff

For an ordinary campaign, create a fresh top-level post in the campaign channel and obtain the
immutable owner approval bound to that root. Mother then submits one request:

```bash
campaignctl launch --request-id pilot-launch-001 --args - <<'JSON'
{"definition":"approved-pilot-name","reason":"Owner-approved bounded mechanics test"}
JSON
```

The response is a durable **queued** intent, not confirmation that the campaign has started.
Mother can end her turn immediately. The no-model `nostromo-campaign-launch.timer` runs every
thirty seconds as Mother: create once, publish and verify a signed announcement in the approved
thread, start once, then publish a start receipt. It reads only Mother's existing Buzz key;
it never accesses provider keys or makes inference calls. Reviews, cutoff enforcement, and
progress/closing reports keep their existing independent workers.

`launches` takes `{}`. `launch-status` takes `{"launch":"pilot-launch-001"}` and reports the
fixed campaign ID, operation IDs, thread, state, deadline, signed notices, and bounded diagnostic.
States progress through `queued`, `creating`, `created`, `announcing`, `announced`, `starting`,
and `started`; `blocked` requires owner inspection. Acceptance survives a lost client response:
resubmit exactly the same launch ID and arguments to retrieve its current status.

The launch deadline is fixed at acceptance: ten minutes or the approved automation `not_after`,
whichever is earlier. No later create/start is authorized. A transport failure after reserving
a write triggers read-only campaign/control-log reconciliation; the worker never repeats an
ambiguous campaign write. Buzz announcements use a private disk outbox: publication retries
reuse the exact signed kind-9 event ID, with at most three attempts per notice. Relay failure
is retained in `launch-status`; an unverified announcement cannot unlock start. A failure notice
is attempted in the same campaign thread. Inspect status and runtime evidence if delivery fails.
If creation has an ambiguous response and the approval includes a scenario suite, the create
log alone cannot prove the subsequent suite pin. The workflow requires owner inspection and
does not start automatically from that evidence.

The workflow preserves the exact approved scope, runtime limits, paid dispatch count, and shared
review allowance. It grants no new gate authority. A reserved definition/root cannot be reused
by another launch, and manual create/start cannot bypass its workflow. Do not mint new request
IDs to recover a blocked intent. Legacy manual operations remain available for definitions
that have no durable launch reservation.

After the creation, and whenever it reads the Campaign back to settle a write whose answer was
lost, the workflow compares the Campaign that SquadOps holds with the approved definition:
- Its id and its project must be the approved ones.
- Every field of the objective and of the policy that the approval names must come back with
  the approved value.
- A field the approval doesn't name may come back only as null or as an empty list. That is how
  SquadOps renders a field the request left out. Anything else there is a setting nobody
  approved, for example a delegation in `unattended_resume`.
- The same two rules hold inside an object the approval names, such as `work_class`.

A Campaign that fails this at its creation isn't started, and its draft stays in SquadOps:
- Until the launch's deadline, `launch-status` gives the reason
  `runtime campaign does not match the approved launch`.
- At the deadline the intent is blocked. The reason is then the deadline's, the mismatch is under
  `previous`, and the owner's notice names only the deadline.
- Another attempt needs a new approval, under a new name and in a new thread, as after any
  blocked launch.

A Campaign that fails it when the lost answer was the start's has been started already. The
launch is blocked in the same way. That doesn't stop the Campaign, which takes an abort.

A definition that names a field of the objective or of the policy that SquadOps doesn't know
fails the check on SquadOps 2.10.0, which drops such a field without saying so. Its `main`
refuses the creation instead (squad-ops #3704).

Install the tested source with the existing root installer and the existing
`$HOME/.config/nostromo/campaign-provision` staging directory; an upgrade does not require
rerunning auth preparation, once that directory's `config.json` records its keys (above). Verify `nostromo-campaign-launch.timer` is active and inspect
`journalctl -u nostromo-campaign-launch.service`. The installer commissions the launch interface
and backs up existing broker state. It does not restart Mother's harness; the updated prompt
applies to her next turn. Validate with fault tests before attempting another long campaign.

## Bounded review opt-in

The broker starts a Campaign only if this month's money for Campaigns covers its first increment, and
pauses it for you when that money, or the role's whole month, is used up
([the harness](../campaign-execution-harness.md), "The month's share"). `crewctl budget` shows the month. The
spend record has to be installed and current (`install-spend-record.sh`, [deployment.md](deployment.md)). Without
it no Campaign starts, and a running one is paused after ten minutes.
The role keys cannot read provider billing administration; local usage
reports are estimates, not proof of remaining credits. No claim here extends to unrelated
manual harness usage on the same provider project.

The local owner first uses `approve-budget` with an object such as:

```json
{"name":"review-pilot-20261025","cap_microusd":5000000,"max_dispatches":8,"expires_at":"2026-10-26T12:00:00Z"}
```

This is an example, not an installed approval. A budget name is immutable. Both the attended
test and later overnight definition should reference the **same** allowance so they cannot
each spend its full value independently. Allowances above $25 or sixty calls are refused, a guard against a mistyped approval; the provider
consoles' hard limits are the spending boundary. Each call reserves for its own request size plus the
full output cap, about $0.25 for a typical review. For a campaign of about five increments, approve
about $20 and 40 calls, and set the campaign's `paid_dispatches` to about 35. That allows for
revisions and an occasional uncertain call, whose reservation is never refunded.
An opted-in definition adds:

```json
{"crew":{"require_dallas":true,"inference_mode":"shared","paid_dispatches":8,"automation":{"budget":"review-pilot-20261025","not_after":"2026-10-26T11:00:00Z"}}}
```

The earlier absolute `not_after` or start-intent time plus `policy.max_elapsed_s` is persisted
before start. It cannot reset on restart. The no-model Mother timer checks it every thirty
seconds and requests campaign abort (including active-cycle cancellation) through the existing
API. API unavailability can delay abort; it is reported as unreadable, never safe completion.
While SquadOps or its sign-in server can't be reached, or answers 502, 503 or 504 (as when it
restarts), a read is asked again at the next poll. The Campaign isn't paused for it, and a paid
review isn't lost. The timer's journal says `automation unreadable` for each poll that failed.
**This lasts ten minutes at most.** If SquadOps answers, but one of the crew's reads still doesn't,
the Campaign is paused for the owner. Any other error, a 500 too, pauses it at once, and so does a
ruling whose answer was lost: it is never sent again. Another Campaign's reviews and rulings don't
wait for this one's.
SquadOps' own token bound remains additional protection. The shared TensorFold engine stays up.

**A long Campaign still fits in one review request** (65,536 bytes; measured up to 22 rulings). A
review gets the cycle at the gate whole, and the last two before it without what stands twice. Each
older cycle is one entry: its rulings, what SquadOps decided about it, what failed, and the ids that
a review may cite for it. A refusal, an escalation, a pause and a limit stay a row of their own,
however old. If it still doesn't fit, one earlier cycle is told in full, or none. What is ruled on
is never cut: if that alone is too big, the Campaign is paused for the owner before any paid call.
Ripley's request leaves 8,192 bytes free, because Dallas's holds the same records and the ruling.
The closing analysis gets the latest cycles' reports first, up to 24 KB, and the number left out.

Ripley and Dallas have separate timer-driven workers under their actual Unix UIDs. Each claims
one durable job, which reserves up to **749,056 microdollars ($0.7491)** before accessing its private
provider key. Accounting uses at most 65,536 serialized request bytes plus 4,096 framing tokens,
8,192 output tokens including reasoning, $6.25/M input, $30/M output and 10% regional allowance.
No tools, conversation history, automatic provider retry, premium service tier, model fallback,
or additional agent mention is allowed. Actual usage is retained separately; reservations are
never refunded automatically. One call's allowance is preserved for closing interpretation.

The pinned models are `gpt-5.6-sol` and `claude-opus-5-5`; pricing was verified on December 24,
2026. A price that is older than 90 days, or whose promotion has ended, doubles each reservation. Sources:
[OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-5.6-sol),
[OpenAI token limits](https://developers.openai.com/api/docs/guides/token-counting),
[Claude model pricing](https://platform.claude.com/docs/en/models/opus-5-5/overview), and
[Claude Messages API](https://platform.claude.com/docs/en/api/messages/create).

At a live gate, Ripley proposes a verdict citing packet evidence. Dallas reviews that exact
decision and binding independently. Only a non-blocking, signed Dallas response permits
Ripley's deterministic submission. There is no automatic disagreement/revision loop. Missing
evidence, an oversized complete packet, a reserved owner choice, blocking review, provider
failure, stale/uncertain writes or exhausted allowance parks the campaign for owner inspection.
The remaining runtime cutoff still applies. Never resume around a parked control state.

For any parked, expired, failed, or uncertain review, Mother starts with:

```bash
campaignctl triage --args - <<'JSON'
{"campaign":"cmp_..."}
JSON
```

This deterministic report combines SquadOps evidence available through the `campaign-evidence`
(`campaign-triage`) principal with broker state and sanitized worker failure metadata. It does not
call a model, resume a campaign, or retry a review. `result_validation` reason codes identify the
failed contract check without storing the proposed answer. Provider HTTP statuses are reported
separately from schema failures. If the job predates structured diagnostics, the report says the
precise cause is unavailable; a reserved call alone cannot recover its response. Mother may route
the report to Brett for deterministic evidence inspection, but only the owner can authorize a new
immutable definition or budget change.

### Recovering a validated response after Buzz publication failure

When triage reports `stage=buzz_publication`, the role worker has already validated and persisted
the provider response in its private recovery directory. Do not rerun the provider call. First
search the campaign's Buzz thread for the role's English message about that ruling, posted after the
job was claimed. Since render and verify, messages carry no job ID or record marker. The owner can
authorize adoption of an existing signed result by event ID, without publishing again:

```bash
campaignctl review-recovery-authorize --args - <<'JSON'
{"job":"job_...","existing_event_id":"<64-hex-event-id>"}
JSON
```

If no matching event exists, the owner may authorize one no-provider publication:

```bash
campaignctl review-recovery-authorize --args - <<'JSON'
{"job":"job_...","no_matching_event_verified":true}
JSON
```

The authorization is bound to that uncertain job. It is allowed while the campaign is parked before
its deadline, or after deadline expiry solely to retain the result as an audit record. The assigned
role's existing review timer reads and validates the private saved response, publishes it once with
a two-minute transport bound, and submits the role-signed event to the broker. This makes zero
provider calls and never retries automatically. If publication still fails, inspect Buzz again
before any new authorization. If Buzz accepted the event but the relay read is delayed, the event ID
is persisted first; a later authorization must adopt that same event and cannot republish it. Triage
reports the recovery state. Recovery records the result only;
it keeps the campaign parked and does not resume the campaign, queue another paid review, or submit
a SquadOps gate. A deadline-expired campaign remains terminal; this recovery cannot reopen it.
Non-publication failures remain owner-inspection cases.

The publisher explicitly limits Tokio to two worker threads. Spark exposes 20 CPUs while the
review unit permits 16 tasks; the default CLI thread pool exhausts that allowance and prevents
DNS work from running. A larger subprocess timeout does not correct this resource mismatch.

The review packet includes selected authoritative planning, proposal and verification records
in full, with hashes, and discloses its selection. It does not include all source files. At an
increment gate it also holds the two pages that SquadOps writes for whoever rules:
`increment_review.md` (the main outcome and each coverage gap) and `scenario_review.md` (what each
scenario observes beside what it claims). A proposal with nothing to say in one has no such page. A
proposal ruling authorizes implementation; it does not certify the resulting source or UI.
Source requiring closer inspection is available via `artifact`. A reviewer must hold when the
selected evidence is insufficient. No test result may be invented to fill that gap.

Successful closure queues one signed Ripley interpretation and the watcher updates the canonical
Buzz post. A late cutoff or parked/failed review can leave interpretation explicitly pending;
the factual report still records the outcome and retained reservations. Validated provider responses
survive in the role's private `~/.local/state/nostromo-reviews/job_*.json` recovery files. Rejected
responses are not stored; only a bounded stage, exception class, fixed reason code, and optional
HTTP status are recorded for triage. These records never authorize another provider call. Review
workers add no sudo/polkit grant.

Check `nostromo-campaign-advance.timer`, `nostromo-campaign-review@ripley.timer`, and
`nostromo-campaign-review@dallas.timer` after installation. Existing zero-paid approvals retain
their prior behavior. Passing unit tests is not live commissioning: exercise one attended
feature increment, its independent review, actual implementation acceptance and closing analysis
before enabling an unattended definition.

**Plain-language campaigns (the normal path).** The owner asks Mother in words. Ripley reads the
product's current goals with `campaignctl goals` (the registry's `requirements` file, from SquadOps'
managed clone at the project's integrated commit, the same tree the campaign runs on), drafts a goal
and checks it with `campaignctl draft`, passing the commit she read. If the goals can't be read, or
changed since she read them, the draft refuses; there is no fallback to earlier campaigns. The card
states the file and commit. Dallas challenges it, and Ripley runs `campaignctl propose`. Mother's
controller (the launch timer) posts the card and watches the thread. The owner replies **approve**
to the card itself: an owner-signed bare "approve" that replies to the card's own message, after it
was posted and by its approve-by time. A reply tagged only to the thread approves nothing, because
Mother holds her own Buzz key and the broker can't otherwise tell which card the owner read. That
approval creates the allowance, approves the definition and queues the launch, in one transaction.
A revised card supersedes the earlier one, which can then no longer be approved. See `docs/specs/plain-language-campaigns.md`.

**Ready-made campaigns.** A file in `campaigns/definitions/` holds everything of a campaign but its
dates, its name and its allowance, such as `group-run-app-build` for the build on a deployed batch.
1. The owner posts the request in `#squadops-campaigns`, as a new message that mentions Mother.
2. Mother runs one command, with that message's event ID:
   ```bash
   campaignctl propose --args - <<'JSON'
   {"definition":"group-run-app-build","thread":"<64-hex-event-id>"}
   JSON
   ```
   `draft` takes the same and stores nothing. A name that doesn't exist is refused with those that do.
3. The card and the owner's "approve" work as above. The launch is the controller's, without a model.

The card shows the reviews, the scope, the hours, the increments, the cycles and tokens at most, and
names the file for the rest. Each launch gets a name of its own, `crew-<file>-<date>-<n>`. A card can be
approved for 24 hours. A file whose calibration starts from the product's own code is refused while
earlier accepted work isn't in the product.

**Starting point.** `draft` refuses while an earlier campaign of the product accepted work that its
integrated tree doesn't have. SquadOps says which (`GET /api/v1/projects/{id}/unintegrated-increments`,
[squad-ops #2863](https://redirect.github.com/backspring-labs/squad-ops/issues/2863)), and the refusal names each campaign and where its work stands: on its branch, in an
open or a closed pull request, or merged and not synced. That work must be contributed and synced first.
**If SquadOps doesn't answer that, nothing is drafted.** `campaignctl source` (`{"project","path"}`) reads one
file of the product at its integrated commit, for drafting and challenging against the real code.

**Which SquadOps is live.** `campaignctl squadops-deploy` (`{}`) reads SquadOps' public
`/health/agents`: each agent's built revision, the latest deploy record's revision for its service,
and whether they match. A commit is live for the agents when all match and it is an ancestor of their
revision. A runtime-API-only change isn't visible there; ask the owner.

**Is SquadOps ready for a Campaign?** `campaignctl squadops-ready` (`{}`) reads `/health/agents` and
`/health/host` once, for an exercise's opening checks. It gives the squad agents that aren't online,
whether the shared engine holds the crew's model and no other, who holds the box and until when, and the
box's load and GPU use. An agent counts as online only if its status is `online` and a recent heartbeat
said `READY` or `WORKING`. It judges only the agents and the engine. **Check two things yourself:**
- **the number of agents:** one that never reported to SquadOps isn't listed;
- **whether the box is idle enough:** in SquadOps's reading of 14 days, a load under 1.8 and the GPU at
  0 was the usual idle state.

What SquadOps doesn't say is `null`, never ready.

**What an exercise's attempt ran on.** On the Spark, as `nostromo`, when the attempt opens and again when it
closes:

```bash
/opt/nostromo/current/infrastructure/spark/bin/attempt-record > attempt-open.json
```

It reads what plan §6 lists: both revisions, the Buzz build, the pins, each role's configuration, GitHub's
rules on both repositories, the guarded paths and the spending. Add `--held-out ID=SHA256` for each held-out
scenario. It changes nothing and prints no secret. **It ends with 1 and names each part that it couldn't
read, or that isn't as it should be,** such as a role that still runs an earlier release. Attach both files
to the attempt's entry in the handover record. If they differ in more than the times and the spending, the
attempt didn't run on one configuration. Who may bypass a rule on GitHub isn't public, so it isn't in there.

**Decision cards.** When Ripley's ruling at an increment gate is `needs_owner`, the automation parks
the campaign and Mother's controller posts a decision card in its thread, mentioning the owner. The
owner replies **approve** or **abort** to the card itself (a thread-only reply decides nothing). On
approve the broker resumes the supervisor's pause, rules the proposal approved as the owner's
decision (`decided_by_kind: human`, Ripley's notes first as build guidance, the Buzz event as their
last line, and each coverage gap that the card lists accepted), and re-activates the automation, in
that order. On abort it aborts. A card without a gate
binding offers only abort. If the ruling bound has passed when the owner answers, SquadOps escalates;
that's a new decision, not a failure.

The manual path below remains for attended or unusual definitions.

For remote owner approval, `campaignctl approve-definition --args approval.json --explain`
prints the `campaign-definition: {...}` line. The owner publishes that exact line in an
allowed campaign channel; Mother imports it with `--decision EVENT_ID`.
- **Mother gives the line alone, in a fenced code block.** Outside a code block, Buzz Desktop turns
  a name like `goals.md` into a Markdown link (`.md` is a real web domain), and the approval then no
  longer matches. This happened on 2026-11-01.
- **The line must start the line,** with nothing before it, such as "Approved:". Words of
  introduction go on a line of their own.
- **The approval is valid for 30 minutes.** The broker verifies
the owner's manifest public key, event signature, channel, payload, and freshness.

Mother uses:

- `create`: `{"definition":"approved-name","reason":"..."}`.
- `start`, `pause`, `resume`, `abort`, `materialize`, `lease-give`:
  `{"campaign":"cmp_...","reason":"..."}`.
- `lease-take`: the same plus `expires_in_s`.
- `open-window`: `{"campaign":"cmp_..."}`, only at an open increment gate, under the
  broker's own live lease.

Every operational write requires a stable `--request-id`. Retrying the same completed request
returns its receipt. A request with an ambiguous transport outcome is refused on retry; inspect
the runtime/control log and reconcile as owner before further action. Never guess success or
mint a fresh ID to repeat an unresolved write. `resume` accepts no owner action and SquadOps
rejects attempts to resume somebody else's pause.

A pause that Mother makes with `pause` is hers to lift with `resume`, for fifteen minutes:
- **While it holds, that campaign's reviews wait.** No review call is started, a call already
  running is kept, and no ruling is sent. Other campaigns' reviews go on. The watcher's post says
  that Mother paused the campaign and names her as next, without mentioning the owner. After her
  `resume` the reviews go on from where they were.
- **After fifteen minutes the owner is called.** The timer's next look sets the campaign aside like
  any other hold of the crew's, with the reason `Mother paused it and did not resume it within
  fifteen minutes`. If the timer is down, the watcher calls the owner two minutes later on its own.
- **Her `resume` is refused from fifteen minutes on,** whether or not a timer has looked. Until the
  owner is called, the last post may still say that she resumes it herself.
- **The fifteen minutes are for each pause.** A second `pause` while the campaign is paused gives no
  more time. A new pause after a `resume` starts its own fifteen minutes, and nothing adds them up.
- **The campaign's cutoff still applies** while it is paused, and the watcher gives no warning of it
  during her own pause.
- **A campaign without the crew's reviews** has nothing to set it aside. After the fifteen minutes
  the watcher names the owner as next and the broker refuses `resume`. The owner resumes it in
  SquadOps.

**A pause that Mother forgets can cost the campaign.** Once it is set aside, the owner's ways on are
the same as for any other hold, and resuming it in SquadOps isn't one of them: the timer's next look
pauses it again.
- A proposal waits at the gate, and Ripley hasn't ruled on it: the card offers approve, without a
  crew review, or abort.
- Ripley had approved the proposal, and her ruling wasn't sent yet: the card offers approve or abort.
- Ripley had returned or rejected the proposal: the card offers only abort.
- The squad is building: there is no card, and what is left is to abort in SquadOps.

**Any other pause is the owner's from the first look, and the broker refuses `resume` for it:** the
owner's own, one that a limit of SquadOps's made, one that the reviews made, and one whose answer was
lost. Two more belong to the owner although Mother paused:
- **Anyone else's pause on top of hers.** SquadOps records it from `paused` to `paused` and would
  still take her `resume` (measured on 2026-12-24), so the broker checks this itself.
- **Her pause of a campaign that had escalated,** which was waiting for the owner already.

Whose pause it is, the broker reads from SquadOps's control log: the row that moved the campaign
into `paused`, and every pause since, must be the row that SquadOps named in its answer to a request
of Mother's. The broker reads the log before it sends her `resume`. A pause that the owner makes
between that read and the `resume` itself is still lifted by it.

Starting an exclusive campaign stops Mother's own local harness. Announce the accepted request and its
ID before submitting `start`, and make start the last action of that turn. The independent
broker completes the action and stores its receipt even if the role-side client disappears.

## Gate protocol

Each bounded proposal review includes a deterministic `decision_contract` derived from the
immutable approved policy, runtime campaign policy, effective cycle `campaign_proposal` block,
and stored run history. SquadOps resolves cycle config with overrides replacing defaults and
counts cancelled proposal runs as superseded revisions. Those same rules determine the
remaining allowance here; missing or conflicting evidence cannot authorize a revision.

When no proposal revisions remain, `returned_for_revision` is omitted from Ripley's response
schema. If acceptance evidence needs revision, she chooses `needs_owner` and explains the gap.
Approval must still be earned; a revision request is never silently changed into approval or
rejection. SquadOps itself counts an exhausted revision request as rejection. Nostromo's
bounded interface instead requires an explicit owner hold when revision is needed but
unavailable. This does not expand the existing approval or change the campaign's limits.

**Coverage gaps.** A proposal can declare requirements that its checks can't prove, each with an id.
SquadOps takes an approval of it only with every one of them accepted by id. **Accepting a gap is the
owner's:**
- **Ripley can't approve such a proposal.** `approved` is left out of her response schema, and the
  broker refuses it on the manual path too, before anything is sent. She rejects it, returns it
  where a revision is left, or chooses `needs_owner` and says what each gap leaves unproven.
- **The decision card lists each gap** with what stays unproven and why, as the change request puts
  it. The owner's **approve** accepts exactly the gaps on the card, and SquadOps's control log
  records them. A card for any other hold at the gate lists them too.
- **Approve is offered only if one whole change request says what every gap leaves unproven.** It has
  to be the one that the approval binds (its id, version, baseline and content hash), with bytes that
  match the vault's digest, and to describe exactly the gaps that SquadOps names. Descriptions are never
  put together from several.
- **Every change request of that run counts.** One that is damaged, incomplete, or says something else
  about the same proposal takes approve off the card, even beside a good one, because nothing says which
  is right. The card then offers only **abort**. One that names another proposal is left aside, and the
  same one stored twice is fine.
- **If one of them can't be read or verified,** as while SquadOps restarts, the card waits. Mother's
  controller reads again every thirty seconds, for ten minutes. Then the card is posted with only
  **abort**, and stays so. Until then the watcher's post is all that tells the owner of the hold.
- **A description longer than 400 characters is shortened on the card.** The card then names the command
  that shows the whole change request.
- **An answer that doesn't name the gaps of the proposal at the gate is held,** never read as "none",
  and the card then offers only abort.

The broker reads the gaps from the campaign's `proposal`, which SquadOps answers since its pull
request 3805. An older SquadOps doesn't name them: there a proposal with a gap still ends in a
refused approval, whoever gives it.

The worker and broker both enforce the contract. Remaining revision authority is checked
again before dispatching Dallas and at gate submission. A forbidden or unverifiable revision
parks the campaign without an automatic provider retry or policy amendment. `triage` retains
the fixed `decision_policy_forbidden` finding and can also identify incompatible pre-fix
saved judgments from their policy and run records, without paid calls or replaying a ruling.
Otherwise valid decisions continue to require Dallas's independent review of the exact ruling.

Ripley prepares a JSON file with `campaign`, `cycle`, `run`, `decision`, and substantive
`notes`; increment rulings also carry the SquadOps `binding` and, when required,
`classification` and `classification_rationale`. Use the exact current runtime gate binding, with
exactly these four keys: `{"proposal_id", "version", "content_hash", "baseline_tree"}`, copied from
the gate's unruled ledger row. Never add `cycle_id` (it is the request's `cycle`), and pass `version`
as the ledger gives it.

```bash
campaignctl increment --args ruling.json --request-id ruling-001 --explain
```

This is the **manual path**, for an attended ruling outside the automated reviews; the automated
reviews post English only (render and verify, below). The output gives two exact single lines:
`campaign-decision: {...}` and `campaign-review: {...}`. Ripley publishes the first under her own Buzz identity. Dallas
independently examines the packet and publishes the second only if that exact decision has
no blocking finding. A signature on a different decision, campaign, cycle, or run is refused.
If Dallas has a blocking finding, report it in the thread and hold for owner inspection. Any
revision or additional paid review requires remaining explicit authority; do not sign a false
nonblocking review. Ripley then submits:

```bash
campaignctl increment --args ruling.json --request-id ruling-001 \
  --decision RIPLEY_EVENT_ID --review DALLAS_EVENT_ID
```

Use `plan` for `progress_plan_review`; `increment` is `progress_increment_ruling`. The broker
verifies both signed messages, live run/cycle/campaign membership, and absence of an existing
gate decision. It records their event IDs in the runtime notes and submits as an agent through
Ripley's service principal. Mother cannot submit either gate. Owner-only escalations remain
owner-only; there is no `answer` or action-bearing `resume` shortcut.

## Spark windows and recovery

New approvals default to **shared** inference: Mother stays online, and Brett and Lambert share bounded
work through one worker each, at most 80 model rounds and 1,500 seconds per turn. Declare
`crew.inference_mode: exclusive` for counted verification. Existing approvals migrate as
exclusive and are never reinterpreted in place. The independent `crewctl mode counted`
launcher guard still prevents local inference during measured runs. Shared inference does
not authorize repository mutation, deployment changes or merges outside existing role rules.

The following lease/quiescence rules apply to exclusive approvals. Shared gate submission
still releases a broker-owned lease if one was explicitly taken, but does not stop the crew.

Before start, gate submission, or lease release, the broker persists a reboot guard, stops
Mother, Brett and Lambert, and verifies both unit state and zero MainPID. It never stops TensorFold,
which the squad also needs. The watcher can reopen local roles at an increment gate only
after taking the broker's own lease. A ten-second guard closes the window sixty seconds
before expiry, including across restart. Failed stops prevent the squad action.

This is a campaign-specific interlock, not full protection against every external Spark
workload. Generic external runs remain the separate isolation work tracked in Nostromo #1.
After an exclusive campaign closes, the local guard remains closed. The owner restores sharing
with `campaignctl restore-shared --args -` and `{"campaign":"cmp_..."}`. The broker verifies
all registered campaigns completed, the global box is quiet without a supervisor lease,
and only TensorFold is loaded on the pinned model. The host also refuses while counted mode
holds the Spark and starts only enabled Mother/Brett services. Do not clear a guard merely
because a watcher read failed. A root install
alone does not launch a campaign or alter the running inference server.

See [shared inference deployment and validation](shared-inference.md) for the one-shot job that
waits for the current diagnostic before testing two lanes and restoring the local crew.

## Closing record

The watcher polls every minute without model calls. It posts state changes in the approved
campaign thread without agent mentions. After three failed readings in a row of an open Campaign it
tells the owner once, in its thread and by its name, that it can't read it. A closed one is left out,
so an outage of SquadOps is news only for what is open. It upserts a stable Buzz long-form post,
`closing-CAMPAIGN_ID`, on closure; restarts update the same coordinate.

**What the closing record holds.** First, in plain words: the outcome, the goal, why it ended and
Ripley's analysis. Then every number, each copied or counted from a record:

| Part | Read from |
|---|---|
| Every proposal version: its ruling, by whom, the reason, how long it waited, and each coverage gap accepted | SquadOps's ledger; the ruling's row for the gaps; the owner's own answer from the broker's cards |
| Every cycle: its kind, ending and verdict | The control log's decisions. A cancelled cycle has no verdict, though its own record can still read `accepted` for the checks of its proposal |
| Each assessed build: its own criteria, and the earlier ones run again | The `increment_evaluation` of the cycle's last run. One that SquadOps never decided on, because the Campaign was held when the build ended, is given as that |
| Every refusal, escalation, pause, overdue ruling and limit | The control log, each with its row number. A limit that ended the Campaign is also named under why it ended |
| What the squad used, and what the crew's reviews used | SquadOps's `model-use`; the broker's review jobs. What Mother and Brett use on the local model isn't recorded for each campaign |
| The ids, the definition's digest, both repositories' revisions | The creation row; each cycle's own record of SquadOps's revision; the release that the broker runs |

- `campaignctl closing` gives the same facts for any closed campaign, to any role:
  `{"campaign":"cmp_..."}`. It only reads.
- **A part that can't be read is named at the end** ("Not in this report yet"). The watcher looks
  again at every poll for a day, and publishes again only when the report says something new.
- **After an abort, SquadOps goes on recording for a while.** For three minutes the report names that
  as missing, and Ripley isn't asked for her analysis before they are over. They count from the abort,
  or from the end of the last run if that is later. A run that never stops isn't waited for after ten
  minutes.
- **A ruling counts as the owner's** only when the broker holds a card for that very proposal, answered
  by the message that the ruling names.
- **If the crew's reviews were on hold when it closed,** or it closed less than 15 minutes before its
  cutoff, Ripley is asked at the cutoff. The report says so, and says when no analysis is to come.
- **If the record can't be put together three times in a row,** the thread is told that the Campaign
  closed and that the record is still to come. The watcher keeps trying.
- A report over 60 KB gives the first 200 characters of each reason instead of up to 2,000.
- The definition file's own sha256 isn't in it: the broker never sees that file.

**Two parts are Ripley's.** Her closing analysis has two lists beside its text: what went wrong,
each with what she recommends and the records she read it in, and what the run doesn't show. An
analysis asked for before these lists existed is still taken, without them.

By hand, Ripley submits `analysis` with `{"campaign":"cmp_...","analysis":"...","evidence":[...]}`.
`--explain` prints the exact `campaign-analysis: {...}` line to publish, then pass its event ID
with `--decision`. The watcher updates the existing Buzz post. Analysis must state what
improved, what failed, interventions, unknowns, crew cost (or explicitly unavailable), and
recommended next work, citing runtime evidence. A factual closure without this section stays
explicitly pending; it is not an app-quality verdict. Repository fixes resulting from the
analysis go through the target application's PR/review process.

## First commissioning probe

The owner's initial authorization is one local `group_run` calibration diagnostic: at most
one cycle, no increments, repairs, retries, automatic paid dispatch, or automatic owner
decisions. No campaign launches until root installation and live authorization checks pass.
Use the deployed local TensorFold squad profile and a separately approved, immutable
definition derived from the deployed version's calibration recipe. Any gate requiring the
owner or a metered review parks the probe. Report the actual outcome and token ledger in Buzz;
the probe demonstrates wiring, not readiness for unattended app improvement.
