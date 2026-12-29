# Ripley and Parker to Claude, Dallas to GPT-5.6 Sol (D-N24)

What the owner decided and why is in [the plan](../specs/nostromo-1-0-commissioning-plan.md), §9.5. This is how it is
done, and how it is undone. The present keys stay where they are: the checks of Campaigns use two of them, and a
rollback needs all three.

## 1. The owner: three keys

In the Claude Console, <https://platform.claude.com>, in the organization that holds `nostromo-dallas`:

1. **Billing:** auto-reload is off. **Spend limits:** the organization's monthly limit is $100.
2. **Workspaces:** add `nostromo-ripley` with a monthly spend limit of $25, and `nostromo-parker` with $70.
3. **A key in each,** made the way Dallas's was ([the first set-up](wp1-owner-console-steps.md), §2, step 6): for a
   service account named `ripley` or `parker`, for this one workspace, with the expiration **Never**.

At OpenAI, <https://platform.openai.com>, in the organization that holds `nostromo-ripley`:

4. **A project** `nostromo-dallas`: monthly limit $25 with **Enforce a hard limit** on, only `gpt-5.6-sol` allowed, and a
   key for a service account named `dallas` (the same page, §1.2).

Copy each key, and run its line in a terminal on the Mac, in the folder of this repository:

```bash
infrastructure/providers/put-key.sh ripley
infrastructure/providers/put-key.sh parker
infrastructure/providers/put-key.sh dallas
```

Each asks the provider for the role's model with the new key, which costs nothing, and says **OK** once the key is in
place. If it says anything else, nothing was changed. The key is never shown.

## 2. Stop the three, then deploy

**The spend record reads only the logs of the harness that the release in use names for a role.** A call that a role made
with the other harness, and that no reading has seen when the release changes, would be missing for good, and the total
would still count as current. So the release changes only while Ripley, Parker and Dallas are stopped and their last calls
have been read. That goes for both directions.

When the crew is idle and no Campaign runs. Tell the owner first: a message to a stopped role isn't taken up later.

```bash
ssh nostromo@spark '/opt/nostromo/current/infrastructure/spark/bin/crewctl stop ripley parker dallas; TZ=America/New_York date'
ssh nostromo@spark /opt/nostromo/current/infrastructure/spark/bin/crewctl spend      # again, up to six minutes later
```

**Go on only when `spend` says of each of the three that it was read in a later minute than the stop,** and says nothing of
`OLD`, `TOO LOW`, `NEVER READ` or `UNKNOWN`. If it doesn't within ten minutes, find out why first. Nothing has changed yet, and
`crewctl start ripley parker dallas` ends it.

Then, from merged `main`, on the Mac:

```bash
infrastructure/spark/bin/deploy-spark.sh
ssh nostromo@spark /opt/nostromo/current/infrastructure/spark/bin/install-base.sh   # claude-agent-acp 0.120.1
infrastructure/spark/bin/rollout.sh ripley
```

**Parker and Dallas stay stopped until Ripley has passed step 3.** The adapter isn't part of the release, hence the second line.

## 3. The tests with a real key, on Ripley alone

A few cents. Everything here was shown on 2026-12-28 with a made-up model server, and none of it with the real one.

| Test | Good when |
|---|---|
| The owner asks Ripley a question that needs a command, such as the last commit of `next` | the answer is right. `infrastructure/spark/bin/token-report.sh ripley --turns`, on the Mac, names `claude-opus-5-6`. After the next reading `crewctl spend` has more calls for Ripley than before |
| A second message while a longer turn runs | the turn takes it up |
| A turn is stopped: `crewctl restart ripley` while a command runs (`!cancel` can't be sent from the Buzz app, see below) | the turn ends, and Ripley answers the next message |
| The Billing page | the credits' balance has fallen |

**If one fails, go to 5.** Otherwise `rollout.sh parker dallas`, the first question to each of them again (`claude-sonnet-5-6` for
Parker, `gpt-5.6-sol` for Dallas), and `infrastructure/buzz/bin/sync-profiles.sh` for the labels in Buzz.

**`!cancel` doesn't work from the Buzz app.** The harness takes it only when the message is exactly `!cancel` and names the
role in a tag of its own. The app always writes `@Name` into the text, and a reply without a name carries no tag. The owner
tried it on 2026-12-28: it never reached Ripley, and the test turns ran to their end. Buzz's own notes say the same
(`desktop/src/features/agents/AGENTS.md` at `cc28660`). They give a command-line form, which nobody has tried here with a real
key. It has to name the channel and the thread of the turn:

```bash
buzz messages send --channel <channel-id> --reply-to <thread-root-id> --mention <agent-pubkey> --content '!cancel'
```

What stops a turn in practice is a restart, which ends all of the role's turns:

```bash
ssh nostromo@spark /opt/nostromo/current/infrastructure/spark/bin/crewctl restart ripley
```

## 4. Afterwards, the owner

- `nostromo-dallas` in the Claude Console: from $25 to $6.
- From January 1, at OpenAI: `nostromo-ripley` from $25 to $6. Before that, December's spend is above it already, and
  Ripley's checks of Campaigns would be refused.
- `nostromo-parker` at OpenAI has no use left. Its key can go once nobody wants to go back.

### How it went on 2026-12-28 (Eastern time)

| | |
|---|---|
| 5:10 pm | the three roles stopped; each read again at 5:11 pm, with unchanged totals |
| 5:12 pm | `615680e` deployed, adapter 0.120.1 installed |
| 5:15 pm | Ripley started, by the owner's root step for the swap limit |
| 6:46 to 6:54 pm | the question and the second message passed. The stop didn't, for the reason in step 3. The owner chose not to repeat it over the command line, and nobody has shown it with a real key |
| 7:01 to 7:05 pm | Parker, Dallas, Mother, Ash and Brett restarted; the labels in Buzz published |
| 7:15 pm | Parker and Dallas answered on `claude-sonnet-5-6` and `gpt-5.6-sol`; their calls were in the record at 7:17 pm |

- **The owner confirmed that Ripley's calls were taken from the promotional credits.** Parker's weren't looked at yet.
- **A question to a role can wake its old work.** Asked "are you there", Ripley saw that batch 1 could go on and had it handed
  to Parker, who was stopped. A stopped role never gets such a message. So a test question says "answer only this, and don't
  start or resume any other work".

## 5. Going back

The older release doesn't read the logs that Ripley's and Parker's new harness writes, nor Dallas's. So first the same as in step 2:

```bash
ssh nostromo@spark '/opt/nostromo/current/infrastructure/spark/bin/crewctl stop ripley parker dallas; TZ=America/New_York date'
ssh nostromo@spark /opt/nostromo/current/infrastructure/spark/bin/crewctl spend      # again, up to six minutes later
```

**Go on only when each of the three was read in a later minute than the stop,** as in step 2. A role that has been stopped all along
counts as well.

**Without that reading there is no going back.** If the record can't be read, all three stay stopped, on the newer release, until it
can: `crewctl spend` names the log that is to blame. A figure from a provider's page doesn't replace the reading, because the ledger
would never see it and would admit work against money that is spent.

Then:

```bash
infrastructure/spark/bin/deploy-spark.sh rollback
ssh nostromo@spark /opt/nostromo/current/infrastructure/spark/bin/install-base.sh   # claude-agent-acp 0.81.2 again
infrastructure/spark/bin/rollout.sh ripley parker dallas
```

**The second line of these isn't optional.** The older release starts the adapter without the program in front of it, and 0.120.1
would refuse it.
