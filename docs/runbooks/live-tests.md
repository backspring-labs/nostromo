# Live tests in Buzz

The owner asked on 2026-12-26 for live tests that they can watch in Buzz. **Each release from 0.1 to 0.5 has at
least one, and closes only once the owner has seen it work.** They come on top of the acceptance evidence in
[the roadmap](../specs/nostromo-release-roadmap.md) and replace none of it. From 0.6 on, the exercises and the
final demonstration are the live tests.

## The tests

| # | Release | The owner | What Buzz shows | What it needs first |
|---|---|---|---|---|
| 1 | 0.1 | asks all six roles in `#nostromo` to report, in one message | six answers in that thread, each from the role itself | `main` deployed and the crew restarted |
| 2 | 0.2 | watches | in `#nostromo`: a paid role stopped at its turn's limit, with the reason and how to bring it back. The phone gets a push. Then the role answers again | test 1; `nostromo-comms-watch` restarted; a low limit for this one test, which the owner sets |
| 3 | 0.2 | asks Ripley in `#squadops-dev` for one small, real item | each step of the item in its thread, from the finding to the owner's acceptance, with a link to its issue on GitHub | #141, #142, their App, the budget ledger (#115), and the posts themselves, which aren't built (#120) |
| 4 | 0.3 | asks Parker in `#squadops-dev` for a small change to a guarded file, on a branch | the pull request, the check that holds it back, and Parker's word that it needs the owner's approval. The owner closes it unmerged | the guarded set with its checks (#125) |
| 5 | 0.4 | asks Mother in `#squadops-planning` for one small campaign, and approves its card | in `#squadops-campaigns`: the launch, each ruling with its reason, a pause and the resume, a card with a gap that the owner accepts, and the closing report | #108, #109 and #110 deployed. This is #101's guided rehearsal |
| 6 | 0.5 | watches | a campaign that waits while SquadOps restarts, and goes on without anybody's help | test 5, and an hour agreed with SquadOps's operator |
| 7 | 0.5 | approves a deploy of SquadOps, and one that is made to fail | the deploy, the failure, and the crew's own way back | #128 |

## Rules

- **It is the real thing:** the deployed release, the real relay, the real roles. A stand-in isn't a live test.
- **Before each one, a session tells the owner** what it will cost, what to type and what should appear. It
  starts when the owner says so.
- **What didn't appear is a failure,** even if the logs show that the work was done.
- **AI sessions don't post in Buzz as a crew role,** and don't answer for one.
- **None runs in an exercise window,** and one that needs the squad waits until the squad is idle.

## Results

One row for each attempt, failed ones too. The cost is what `token-report.sh` gives for the paid roles.

| Date and time (ET) | Test | Release commit | Result | Cost | Thread |
|---|---|---|---|---|---|
| 2026-12-26, 14:18 | 1 | `6b85fca` | Five of six answered. Ash wrote an answer and didn't send it: the message said to use no tools, and a role is only heard when it runs a command to post | $0.55 | [thread](buzz://message?channel=9f4ab953-d3ce-4335-be39-3a5f6db007c3&id=eab263ea9554eb6a6ce367087d01c5801b8396e495faf8f157443c52d70a33d0) |
| 2026-12-26, 14:22 | 1, Ash alone | `6b85fca` | Ash answered. **Passed:** the owner has seen all six | $0 | the same |
| 2026-12-26, 14:25 | 1 again | `6b85fca` | Four answered. Ripley and Parker read it and posted nothing, and only the owner noticed ([#146](https://github.com/backspring-labs/nostromo/issues/146)) | $0.31 | the same |
