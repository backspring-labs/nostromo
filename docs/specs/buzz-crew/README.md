# Crew status for Buzz Desktop

**Proposal for owner review · revision 0.2 · January 2, 2027**

**Target** — Buzz Desktop 1.0.21 on macOS, external plugin API v1

**Scope** — One private, read-only page for the operator of the Nostromo crew

The operator opens **Crew status** to answer three questions. Who is working? Which agent needs attention, and why? Will the shared funding last through the month? A single page combines a roster with two funding meters. Reading it consumes no model turns.

**Decision requested.** Allow an owner-only, read-only status page as an exception to the [commissioning plan §10][plan] and [Buzz alignment §9][alignment]. They defer an operator console and a custom Desktop roster. This page would leave Buzz's agent inventory, identity management and controls alone. The existing decisions remain in force until the owner records a change. This proposal adds no graduation requirement and grants no production access.

**What changed.** The budget panel spans the crew grid and keeps both providers side by side. A cached HTTPS API over Tailscale replaces the proposed SSH transport. The public build works with generic identities, locally drawn artwork and sample data. Private branding is an optional build input.

## 1. Design decisions

| Area | Decision |
|---|---|
| Navigation | One primary Buzz page named **Crew status**. Keep Buzz’s navigation and window controls intact. |
| Header | A white, two-line identifier on black, a green lowercase `> crew status` prompt and a dark horizon. |
| Budgets | One compact full-width panel aligned to the card grid, Claude left and OpenAI right at every width. |
| Roster | One persistent card per configured crew member. Six enabled roles and one intentionally deferred role in the sample. |
| Interaction | **All crew**, **Working**, **Attention**. Flip any card in place to inspect evidence, constraints and budget details. |
| Authority | Display only. No approvals, assignment changes, restarts, model switches, spending controls, message sends or changes to crew policy. |

### Visual references

Download [preview.html](preview.html) and open it locally. The fixture has no external dependencies, credentials or network access. The illustrations below show the generic build. The HTML is the interaction reference.

| View | Inspect |
|---|---|
| [Roster](preview.html#crew) | White two-line identifier, green prompt, full-width budget strip, 7 cards and current/last activity. |
| Working and Attention | Choose the filters for three active turns or the two actionable examples. The budget strip stays in place. |
| [Overview and details](preview.html#lead) | Compare both sides of the lead card using the footer link. On the roster, Details flips only the selected card. |
| Month pace | Open the help dialog to inspect thresholds and the fixed subscription segment. |

The comparison route and sample clock are fixture-only. Release illustrates an intentionally deferred role. The current manifest assigns release engineering on local inference. Never derive live state or funding from the fixture.

![Wide overview with shared meters and role cards](overview.svg)

![Activity and detail faces of the lead card](details.svg)

### Crew and responsibilities

The role ID is stable. Display titles are presentation copy. Changing a title grants no permissions and never changes a Buzz handle, prompt, routing rule or approval gate.

| Grid order | Agent | Dashboard title | What the operator should see |
|---|---|---|---|
| 1 | Lead | **Engineering Lead** | Plans, architectural decisions and gate rulings within delegated authority. |
| 2 | Builder | **Implementation Engineer** | Implementation, builds and engineering handoffs. |
| 3 | Reviewer | **Decision Review Officer** | Independent review of decisions, code and evidence. Reviewer can challenge Lead. Review does not transfer final decision authority. |
| 4 | Control | **Mission Control** | Routing, coordination, monitoring and escalations. |
| 5 | Support | **Supporting Engineer** | Bounded implementation and evidence collection. |
| 6 | Analyst | **Research Analyst** | Read-only research and comparisons. |
| 7 | Release | **Release Engineer** | Show preparation and deployment of Next when confirmed. Use a standard card unless explicitly deferred and stopped. |

Use deployed configuration for model, provider, harness, host and budget profiles. Resolve the internal role to an opaque alias at the exporter. Match private display names and portraits locally by that alias. A role’s current primary model and the provider that paid for an earlier call can differ.

## 2. Page layout

### Header and budget panel

At a 1,360 px page width, center a 1,248 px content area with approximately 56 px side margins. Measure **Buzz’s available page width**, including the effect of the sidebar. Never use the physical monitor width to choose a layout.

- Use one accessible heading. Place a white two-line identifier on black above the prompt. Keep the right side clear for a decorative horizon. The optional private build can substitute a mark, registration and scene in the same area.
- Set the lowercase prompt in system monospace, green `#86ffab`. Type the eleven characters after the chevron once on entry over 750 ms. Blink the block three times and leave it solid. Skip both animations for reduced motion. Never replay them on refresh.
- The panel spans **100% of the available grid width**, with equal columns, a thin vertical divider and a single rounded border. Use container width for the budgets, page width for the roster. Never stack providers or collapse the breakdown into a hover target.

| Panel width | Within each provider |
|---|---|
| 1,060 px and up | Label, flexible meter and amount across one row, with the breakdown under the meter. About 48 px tall at the reference size. |
| 740–1,059 px | Label above amount at left, meter above breakdown at right. About 62 px tall. |
| 557–739 px | Label and amount across the top, meter then breakdown below. |
| Up to 556 px | Label, amount, meter and two short detail lines in each half. Wrap text before clipping. |

### Toolbar and grid

Left-align the three count-bearing filters. Right-align the latest successful snapshot time in Eastern time, freshness indication and **Month pace · 50%** help control. Replace 50% with actual elapsed month time. Allow wrapping. The help control explains tick placement, color boundaries, the fixed fee and estimate limitations.

| Available page width | Layout |
|---|---|
| 1,051 px and above | Three equal columns, two main rows in the reference configuration. A deferred release role spans the final row as a compact card with portrait, role, state, billing, activity and Details. |
| 701–1,050 px | Two columns. Allow the deferred card to span both if needed for legibility. |
| 700 px and below | One column. Put the meters and toolbar on separate rows. Preserve all actions and both activity fields. |

Maintain a stable roster order across refreshes. Use 16–18 px gutters, deep navy cards, a fine slate border, 16–17 px radius, and about 20 px internal padding. Match the render’s near-black background `#060A10`, cards `#101823`, primary text `#F5F8FD`, secondary text `#A8B6C8` and border `#334050`. Use system sans for body text, tabular numerals for money and compact monospaced activity labels. Reserve display lettering for the title.

## 3. Agent cards

### Front

1. **Identity.** Rounded portrait, name, role and primary model. A dot and text at top right show operating state. Allow “Decision Review Officer” to wrap without colliding with the state.
2. **Cost.** Metered agents show estimated month-to-date spend, role cap, percentage, risk icon, label and white pace tick. Local and subscription roles get a billing strip of equivalent height.
3. **Current activity.** One concise, evidence-backed action or waiting reason with elapsed time. Examples include “Reviewing NW-42 · rollback verification” and “Waiting for the staging image”. When only a queued job is known, say “Work queued”. When healthy and idle, show availability.
4. **Last activity.** Latest distinct, attributable completed or ended action and relative time. Show failure or cancellation when known. Never repeat the current action as a completed result. Provide the exact Eastern time on focus or hover.
5. **Footer.** Completed turns today, counted from midnight UTC, and **Details** with a flip icon. Count distinct terminal turns, including failures, once each. If coverage is incomplete, show “Turns unavailable” or a labeled last signal. Never count messages, API calls or tool calls as turns.

### Back

Keep name, portrait, role and status visible. Show host, harness, primary model and any separate review model, funding source, latest relay ping, work reference, blocker or incident, and data timestamps. Give the most actionable explanation first. Allow vertical expansion for long details without hiding the return control.

| Billing type | Additional detail |
|---|---|
| Metered | Pace target, estimated spend, reservations, protected amount, turn buffer, role balance for new work, applicable shared balance and month-end estimate. |
| Local | Engine and host, recent work, queue or health evidence where available. “Local inference” conveys no per-call API charge. |
| Fixed subscription | Plan, fixed cost and last verified activity. Do not infer a provider usage quota from the subscription price. |
| Deferred or excluded | Reason, known configuration and last real evidence. No fictional usage, heartbeat or zero-dollar progress bar. |

**Interaction.** Clicking the card or choosing Details reveals the back. Choosing Overview or pressing Escape returns to the front. Enter and Space operate a real button with an agent-specific accessible name. Keep focus on that control, preserve scroll position, and let several cards remain open. Refreshes may update their contents but cannot reset their side or the filter. Links and text selection do not flip a card. Use a short 180–250 ms transition and an immediate switch for reduced motion.

### Worked example · Lead

At 7 AM Eastern on January 16, the reference month is half complete. Lead shows **$25.50 / $75 · 34% · On track**. The model is Claude Opus 5.6 in the fixture. The card front shows the release-plan review and the prior handoff to Builder.

| Back field | Fixture value |
|---|---:|
| Pace target | $37.50 |
| Reserved for work | $8.00 |
| Protected for checks and recovery | $9.00 |
| One-turn buffer | $5.00 |
| Role balance for new work | $27.50 |
| Projected month-end spend | $51.00 |

The role balance is $75 − $25.50 − $8 − $9 − $5. A lower shared balance can limit what can actually be reserved. Show both balances separately. Never present a positive role balance as authorization to start work.

## 4. Budget semantics

### Independent views of the same calls

**Role meters** answer how much of an agent’s allocation has been consumed. **Provider meters** answer how much has been charged to a funding source. Never add those two views together. The display uses the existing ledger’s estimates. The provider and Nostromo remain responsible for enforcing limits.

| Reference fixture | Allocation | Used | Expected display |
|---|---:|---:|---|
| Lead | $75 | $25.50 | 34% · green |
| Builder | $45 | $23.85 | 53% · yellow |
| Reviewer | $25 | $16.50 | 66% · red |
| Claude credits | $100 | $49.35 | 49.35% · yellow |
| OpenAI total | $45 | $36.50 | $20 fixed plus $16.50 of $25 API · red on API portion |

The fixture assumes no cross-provider reviews. Production rules follow the funding source of each call.

- **Claude.** Use the ledger’s shared `credits.budget` and `credits.spent`. Lead’s and Builder’s caps total $120 against a shared $100 pool. Show each contributor’s actual `from_credits`, including Reviewer when applicable. Group any remaining attributable spend as “Other” with detail. Never silently assign a difference to Builder or Lead.
- **OpenAI.** The reference envelope is $20 fixed for ChatGPT Plus and $25 metered. The $150 monthly cash ceiling is a separate guardrail. Include the fixed amount once as committed cost. Label it “fixed” without claiming that an invoice has settled. Show cash-funded calls by actual provider, including Lead’s OpenAI reviews and excluding Reviewer’s Claude-funded reviews.
- **Attribution.** Use an authoritative provider subtotal if exposed. Otherwise add a small read-only projection alongside the existing ledger calculation that groups recorded calls by their priced model and funding source, including prior roles and model switches. Current role rows alone can omit former roles. Do not infer OpenAI spend by subtracting shared credits from incomplete role totals. If a source cannot be reconciled, show the affected total as unavailable.
- **Reservations.** Use the ledger’s `reserved`, `protected`, `turn` and signed `free` values. Reservations and buffers do not fill spend bars. A negative balance shows “No room for new work” and its shortfall. Show the shared constraint when it binds. Never double-count one call because several work items claim it.

### Meter calculation

Use integer USD cents from the ledger. Convert dollar-denominated configuration and spend inputs once at the adapter boundary using the existing rounding convention. Rates use unrounded ratios. Round only the displayed amounts and labels.

Let **p** be elapsed seconds divided by total seconds from the start of the UTC calendar month to the start of the next. Clamp to 0–1. Use each meter’s observation time. Keep its tick fixed if the underlying reading goes stale. Let **u** be metered spend divided by metered allocation.

| Element | Rule |
|---|---|
| Ordinary meter | Fill to **u**. White tick at **p**. Target spend is allocation × **p**. |
| Fixed plus metered | Let **F** be fixed cost, **A** the API allocation and **S** the API spend. Neutral segment ends at **F / (F + A)**. Colored fill ends at **(F + S) / (F + A)**. Tick at **(F + p × A) / (F + A)**. Judge risk on **S / A** alone. |
| Green · On track | More than 5 percentage points below pace. |
| Yellow · Near pace | Within 5 percentage points of pace on either side, inclusive. |
| Red · At risk | More than 5 percentage points ahead of pace. At or above the cap, override with **At cap** or **Over cap**, even late in the month. |
| Projection | After 24 hours of valid coverage, use metered spend divided by **p**. Add the fixed fee once for the combined forecast. Before that, show “Too early to project”. This is a constant-rate estimate. |

At 50% of the month, 45% and 55% are both yellow. The OpenAI target is **$32.50**, or **72.22%** of the combined bar. Actual fill is **81.11%**. The fixed segment stays muted. Both provider and role meters expose numeric values, target and risk in accessible text.

Test zero spend before the color bands. Use green `#57DFAA`, yellow `#FFD267`, red `#FF777C` and a high-contrast white tick. Clip the graphic at 100% while preserving the actual spend and percentage. A confirmed zero spend with a positive cap reads “No spend yet” in neutral. Missing data, zero allocation and non-metered plans have distinct labels and no ratio. At month rollover, discard the previous period’s totals immediately. Wait for a valid new-period reading.

## 5. State, activity and attention

Keep **operating state**, **communication health**, **budget risk** and **data freshness** independent. A ready reviewer can be over pace. A working builder can be near pace. A stopped role may have been paused deliberately.

Apply the following precedence to fresh evidence. A missing or contradictory observation affects only the fields it prevents the page from knowing.

| Evidence | Card display |
|---|---|
| Explicitly deferred and stopped | **Offline · Deferred**. Exclude from Attention unless there is a separate incident. |
| Confirmed failure or unexpected stopped service | **Crashed** for a failed unit, **Offline** for a confirmed stop. Retain the reason. |
| Unit starting or stopping | **Starting** or **Stopping**. Discard work evidence belonging to a previous invocation. |
| Budget pause, model refusal, turn limit, explicit blocking dependency | **Waiting**, with the actual reason and known resume time. Never offer a restart button. |
| Fresh, attributable active turn | **Working**. Show an item title only when the turn is linked to that item. |
| Work outstanding without proof of execution | **Waiting · Queued**. A routine queue alone is not an incident. |
| Healthy communication, running unit, no outstanding work | **Ready**. Quiet time is normal. |
| No trustworthy evidence | **Unknown**, with “Stale” or “Unavailable” and last observation time as appropriate. |

Display an independent incident indicator for `unreachable`, `not_receiving`, `not_consuming`, `degraded`, `unwatched` or an open incident. Never turn a failed ping into a crash diagnosis. A systemd active flag alone cannot establish readiness.

- **All crew** includes every configured role. **Working** includes only confirmed active turns. **Attention** includes red role budgets, exhausted capacity, actionable waits, unexpected outages, open communication incidents and stale or failed required readings. Count each role once. Yellow alone stays out. A shared warning stays visible above every filter and does not implicate every contributor.
- Preserve filters through refresh. If a focused card leaves the result set, return focus to the selected filter. Show “No agents need attention” only when required evidence is current. During a system-wide outage use one page warning and mark counts unknown.
- Work ownership is context. A holder can be idle and a reviewer can be active without holding an item. Never assign the most recent issue or message to an unrelated turn. If the only verified fact is a turn ending, say “Turn ended” with its time. Prefer deterministic summaries built from an action, a verified item reference and a short safe title. If several items could match, show a generic action and keep the assignment list on the back. A completed turn does not establish that a response was sent or a PR passed review.

## 6. Buzz Desktop plugin contract

The target is **Buzz 1.0.app 1.0.21** on macOS with external plugin API v1. The installed bundle version and tagged author guide, pages, host and relay types were checked. The browser prototype exercises the layout only. No plugin or endpoint has been installed.

Build a separate two-file plugin under a proposed `plugins/crew-status/` source tree. Leave the existing `.plugin/plugin.json` persona pack alone. Bundle a single `plugin.js` ES module with scoped styles and the host's React. No runtime imports, remote assets, global CSS or separate chunks. Register synchronously within the ten-second activation limit. The fixture build omits network grants and uses a distinct ID.

This illustrative live `manifest.json` uses a reserved example origin. Provision one dedicated HTTPS origin in the private build. Enter a revocable, read-only credential in Buzz's own secret form. The bundle never contains its value.

```json
{
  "id": "xyz.backspring.crew.status",
  "name": "Crew status",
  "apiVersion": 1,
  "description": "Read-only crew activity and spending",
  "host": {
    "networkOrigins": ["https://crew.example.invalid"],
    "secrets": [{
      "id": "snapshot",
      "label": "Crew snapshot reader",
      "origins": ["https://crew.example.invalid"],
      "header": "Authorization",
      "scheme": "Bearer",
      "methods": ["GET"],
      "pathPrefixes": ["/v1/crew/"]
    }]
  }
}
```

Registration and request sketches use the tagged APIs. The component factory, scope check and validation belong in the bundle. Run the request only inside the authorized page lifecycle.

```js
export const inject = ["react", "pages", "relay", "host"];

export function apply(ctx) {
  ctx.pages.register({
    id: "crew",
    title: "Crew status",
    layout: "workspace",
    primary: true,
    component: createCrewPage(ctx.react, ctx)
  });
}

async function readSnapshot(ctx) {
  return ctx.host.request({
    method: "GET",
    url: "https://crew.example.invalid/v1/crew/snapshot",
    secretSlot: "snapshot",
    timeoutMs: 3000
  });
}
```

### Viewer and community

Read `ctx.relay.snapshot()` and subscribe with `ctx.relay.subscribe`. Require a ready, uncached, non-denied session, exact configured origin and viewer, matching scope and any pinned community ID. Missing bindings fail closed. On session, generation or scope change, blank the old view before painting, cancel schedules, and discard late responses using a generation check after every await. Unsubscribe on unmount or disable. Keep elapsed-time and freshness checks independent of polling.

Plugins run unsandboxed. The UI binding reduces accidental disclosure when switching communities. The server independently requires the allowed tailnet client **and** a valid reader credential. Install reviewed bundles only. Never pass a role, channel, key, query or arbitrary URL from the UI. No shell, file grant, model tool, message access or relay write is required.

## 7. Read-only data path

**Proposed route** — Buzz on the Mac uses one private Nostromo endpoint on the Spark over Tailscale. The Nano continues its existing relay duties. The API has no work-service or log access. API requests cannot cause collection.

1. **Prepare independently.** At most once per minute, one non-overlapping Spark task reads small, already-produced observations through approved interfaces. Reuse the existing spend cadence. Never rescan transcripts, poll each agent, wake inference, invoke a provider or ask the relay to emit extra events. Missing authorized evidence yields unknown fields. Validate, write a temporary file and atomically replace the sanitized snapshot. A failed export cannot refresh the prior timestamps.
2. **Serve one resource.** A separate unprivileged reader can only read that file. Bind a dedicated TLS origin to the tailnet, restrict access to the owner device and enforce an independently revocable credential. No public listener, Funnel, general file server, redirects or other routes. Accept only `GET /v1/crew/snapshot` without a query. Return `200 application/json` with `Cache-Control: no-store` and at most 65,536 UTF-8 bytes. Reject unauthorized requests before file reads. Return 503 without internal errors if no usable export exists, and 429 for excess requests. Never log credentials or bodies.
3. **Read while visible.** One immediate fetch on eligible entry. Coalesce manual and timed refresh, one in flight and at most one start per 60 seconds per session. Stop while hidden, on a different page, or after disable. Check status, media type, byte limit, schema, period and time order before rendering. For 401/403 clear sensitive rows and stop until reauthorized. For network, 429 or service failures show the last same-session observation as stale and back off 60, 120, then 300 seconds. Honor longer server delays. Distinguish last success from last attempt. Check age even while a request hangs.
4. **Prove it first.** Test host access to the actual tailnet DNS name and certificate with a fixed synthetic response. If Buzz blocks the origin, keep live mode off. Never weaken TLS or open a public route. Consider the SSH alternative only after a separate owner decision.

| Alternative | Trade-off |
|---|---|
| Restricted SSH command | Can read a prepared file, but adds command permissions, key custody and machine-specific configuration. Keep as a contingency only. |
| Direct agent or relay queries | Multiply reads, couple refresh to active services and cannot establish authoritative spend. |
| Wait for upstream inventory or Continuum | Lowest maintenance. Choose this if the owner declines the exception or existing surfaces cover both activity and funding. |

### Source map

| Evidence | Proposed input and boundary |
|---|---|
| Configuration | `crew/manifest.yaml`, `crew/budgets.yaml` and `crew/prices.yaml` supply role, provider, model and allocation. Export only the fields needed by the page. |
| Service and communication | Use the same unit, invocation, pause and turn-limit observations as `crewctl --json status` and existing per-role B0 summaries. Normalize Eastern times with `America/New_York`. Treat ambiguous timestamps as unknown. No private watch state or outbox. |
| Work | Confirmed work-record projection only. Suppress pending and conflicting revisions. No journal access, operator impersonation, new work-service caller or socket permission. |
| Activity | Use existing attributable start and terminal observations when available. Deduplicate by role, invocation and turn ID. D-N21 freezes the harness and journal readers. Leave unsupported activity and counts unknown. Propose any new instrumentation separately. |
| Spend | Reuse the existing five-minute readings and authorized ledger view. A missing, unpriced, failed or old reading invalidates dependent claims. If an approved projection is absent, leave the section unavailable until the owner approves one. No provider admin keys, reservation calls or extra log reads. |

Show placeholders on first load and announce failure or recovery once. Keep summaries to 160 characters, generated from allowlisted actions and safe references. Exclude prompts, message bodies, raw titles, logs, keys, private paths, URLs and unfiltered errors. Render as text. Keep no disk cache or analytics.

### Versioned snapshot

This is a proposed **normalized interface**, not an example of raw Buzz or crewctl output. The example is abbreviated to one agent. Production includes all configured roles, even when one source is unavailable. Treat the example as a wire contract for review. The static prototype hardcodes illustrative numbers, labels and times. It does not implement live freshness or accounting.

```json
{
  "schemaVersion": 1,
  "generatedAt": "2027-01-16T12:00:00Z",
  "periodStart": "2027-01-01T00:00:00Z",
  "periodEnd": "2027-02-01T00:00:00Z",
  "currency": "USD",
  "providers": {
    "claude": {
      "asOf": "2027-01-16T12:00:00Z",
      "quality": "current",
      "capCents": 10000,
      "spentCents": 4935,
      "byRoleCents": { "lead": 2550, "builder": 2385 }
    },
    "openai": {
      "asOf": "2027-01-16T12:00:00Z",
      "quality": "current",
      "fixedCents": 2000,
      "apiCapCents": 2500,
      "apiSpentCents": 1650
    }
  },
  "agents": [
    {
      "id": "lead",
      "modelLabel": "Claude Opus 5.6",
      "host": "Spark",
      "harness": "Claude ACP",
      "unit": { "invocationId": "run-4", "active": "active", "enabled": true, "asOf": "2027-01-16T12:00:00Z" },
      "comms": { "state": "healthy", "lastPing": "2027-01-16T11:59:52Z", "asOf": "2027-01-16T12:00:00Z" },
      "activity": {
        "asOf": "2027-01-16T12:00:00Z",
        "invocationId": "run-4",
        "turnId": "turn-19",
        "phase": "running",
        "current": { "text": "Reviewing the SquadOps 3.0 release plan", "startedAt": "2027-01-16T11:48:00Z" },
        "last": { "text": "Assigned the staging build to Builder", "endedAt": "2027-01-16T11:36:00Z" },
        "turnsToday": 18
      },
      "budget": {
        "kind": "metered",
        "quality": "current",
        "asOf": "2027-01-16T12:00:00Z",
        "funding": "claude_credits",
        "capCents": 7500,
        "spentCents": 2550,
        "reservedCents": 800,
        "protectedCents": 900,
        "turnCents": 500,
        "freeCents": 2750
      }
    }
  ]
}
```

- **Contract.** Require known schema, valid UTC period, unique role IDs and finite integer cents. Budget kinds are `metered`, `local`, `fixed`, and `excluded`. Use `null` for unknown values. Support an optional review model, source-specific reason codes, shared `freeCents`, incident state, work reference, blocker and restart count. Use stable role aliases on the wire and resolve display titles locally. Never deserialize executable content or render untrusted HTML.
- **Time.** Normalize timestamps on the Spark. B0 currently writes Eastern time strings ending in ET, UTC fallback strings, or “never”. Resolve Eastern values with the America/New_York timezone. When a repeated hour cannot be resolved reliably, show an unknown time. Never parse these as the Mac’s local time.
- **Freshness.** Proposed UI limit for the snapshot, activity and B0 observation is 150 seconds. The spend collector runs every five minutes. Respect its `current` flag, unpriced calls, failed reads and 900-second age limit. Use the same 150-second limit for service and work observations. Reject future and missing observation times. A fresh wrapper cannot revive an old reading. Suppress risk and forecast on invalid estimates. Ledger-wide uncertainty invalidates dependent balances even when a role’s spend is still known.
- **Recovery.** Keep the last good same-session view in memory with an explicit timestamp and stale banner after a transient read failure only. Never show stale Working or Ready badges as live. Retry with 60, 120 and 300 second delays, resetting after success. Reject old, out-of-order or wrong-period responses. Never silently replace a live failure with sample data.
- **Privacy.** Limit the response to 64 KiB and individual visible summaries to 160 characters. Use allowlisted plain-text summaries and bounded reason codes. Do not return prompts, private messages, raw logs, secret paths, account keys, unfiltered incident details or shell errors. Keep no persistent activity cache, analytics or external image requests.

## 8. Acceptance criteria

| Check | Expected outcome |
|---|---|
| Visual fidelity | At 1,360 px the two-line identifier, terminal prompt, generic horizon, continuous stars, divided budget panel and all seven roles match the reference. |
| Responsive behavior | Test both sides of 557, 740 and 1,060 px panel widths and pages at 320, 390, 768, 1,024 and 1,360 px. Match both grid edges and keep the providers side by side. No clipped labels, overlapping controls or horizontal page scrolling. Test inside Buzz with the sidebar open. |
| Interaction | Reference counts are **All crew 7**, **Working 3** (Lead, Builder, Control) and **Attention 2** (Reviewer, Support). A role meeting multiple criteria counts once. Flipping, keyboard activation, Escape, focus, reduced motion and refresh preservation work on every card. |
| Budget math | Match all amounts in §§3–4, including the $32.50 OpenAI target. Test both yellow boundaries, 100%, overspend, negative free balance, zero cap, zero spend, month start, leap February and UTC rollover. |
| Funding accuracy | Move $2 of Lead’s fixture spending from Claude to OpenAI without changing role spend. Claude falls to $47.35 and OpenAI rises to $38.50. Also test Reviewer charging Claude, a switched role, a departed contributor and unpriced calls. |
| Activity integrity | A running service with B0 failure never appears healthy. An admitted event alone never becomes Working. A returned turn alone never becomes a successful review. Stale records, retries and restarts cannot create duplicate turns. |
| Failure isolation | With timeouts, oversized responses, malformed JSON or missing sources, show the relevant empty or stale state. A missing avatar falls back to initials. A missing budget does not erase activity. A viewer or community change clears all previous data. |
| Buzz lifecycle | Install the two-file folder through **Settings → Plugins → Manage plugins → Add → Browse**. Confirm a single primary page via `plugin_status` where available. Verify reload, disable, re-enable and uninstall. No duplicate pollers or background reads from an unopened page. |
| Least access | Inspect the manifest and a sanitized sample payload. Demonstrate that the read identity cannot access other paths, write, or read raw sources, that the page creates zero model turns, and that no crew, relay, GitHub or ledger state changes. |

## 9. Implementation and review

Each step is a separately reviewed change after the owner resolves the scope question. Stop at the first failed gate.

1. **Fixture plugin.** Implement the two-file external page and typed snapshot decoder. Drive all UI state from local examples, with no host grants. Install in a disposable Buzz profile and confirm focus, filters, keyboard controls, stale states and the available width with the sidebar open.
2. **Read contract.** Inventory existing approved data products, then build a deterministic exporter on synthetic inputs under `runtime/`. Include unknown and partial-source cases. Verify valid and invalid readings, provider reconciliation and expiry. Do not add journal readers. Require separate approval for every new production data grant.
3. **Private transport.** Prove a synthetic response through Buzz before connecting any live source. Keep listener configuration, network ACLs and secrets private. Verify a wrong device, wrong credential, expired grant, other method, query, unapproved path and redirect all fail. Repeat after revocation.
4. **Measured trial.** After authorization, compare matched idle and active windows with the feature off, export only, and the page open. Record CPU time, peak RSS, bytes read, API requests, relay activity, model calls and inference throughput. Proposed targets are one export per minute at most, under 250 ms CPU per export, under 64 MiB additional peak RSS for exporter and reader combined, zero added Nano jobs and zero model calls. Treat a repeatable throughput regression outside baseline variability as a stop. These are acceptance targets, not measured results.
5. **Roll back.** Disable the page, revoke the reader and its tailnet access, stop the API and timer, and remove only the sanitized export. Verify the existing collectors, relay and crew continue unchanged. A changed host grant requires an explicit plugin update.

### Public and private builds

Build the default directly from public sources with role labels, initials, a neutral mark and a locally drawn horizon. Map stable opaque role IDs to display labels. Do not send private names through summaries or work titles. Use a separate private asset repository for the branded title paths, portraits, names and artwork. Pin a reviewed revision in a private build environment. Accept only data and validated assets, never executable overlays. No public submodule, public CI checkout, live image fetch, source map, fixture or release artifact may embed private inputs. A missing overlay or individual portrait falls back to the generic design. Neither build can change authority, routing, funding or scope.

**Review questions.** Is the narrow exception worthwhile before upstream inventory ships? Which already-authorized sources can supply trustworthy current activity and provider totals? Does the installed host accept a credentialed GET on the tailnet? A negative answer can leave us with a fixture or partial readout. It cannot justify broader privileges.

### Technical references

Buzz Desktop **v1.0.21** is the compatibility target. Use the tagged source if current online examples differ.

- [Buzz plugin authoring guide](https://github.com/block/buzz-app/blob/v1.0.21/docs/plugin-authoring-guide.md) and [plugin model and trust boundaries](https://github.com/block/buzz-app/blob/v1.0.21/docs/plugins.md)
- [Author types](https://github.com/block/buzz-app/blob/v1.0.21/src/plugins/author.ts), [page registration](https://github.com/block/buzz-app/blob/v1.0.21/src/features/pages/service.ts), [relay session](https://github.com/block/buzz-app/blob/v1.0.21/src/features/relay/service.ts) and [host commands](https://github.com/block/buzz-app/blob/v1.0.21/src/features/host/service.ts)

Nostromo reference revision **c939cfab**. Re-read the deployed configuration for live values.

- [Crew manifest][roster], [budget profiles][caps], [pricing][prices] and [work authority][authority]
- [Operator CLI][cli], [B0 communication signal][b0], [per-role signal writer][watch] and [work record][work]
- [Budget ledger][ledger], [spend freshness][spend] and [operational instructions][ops]

[roster]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/crew/manifest.yaml
[caps]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/crew/budgets.yaml
[prices]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/crew/prices.yaml
[authority]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/crew/work.yaml
[cli]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/infrastructure/spark/bin/crewctl
[b0]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/docs/specs/b0-health-signal.md
[watch]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/infrastructure/spark/bin/comms-watch
[work]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/runtime/work/writer.py
[ledger]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/runtime/budget/ledger.py
[spend]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/runtime/budget/spent.py
[ops]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/AGENTS.md
[plan]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/docs/specs/nostromo-1-0-commissioning-plan.md
[alignment]: https://github.com/backspring-labs/nostromo/blob/c939cfab7460d317eff07b01ff20eb6cf778096f/docs/specs/buzz-1-0-alignment.md
