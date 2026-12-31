#!/usr/bin/env bash
# The Nostromo crew launcher — Bootstrap Plan §13.9. Runs ON the Spark, AS the role.
#
# Generalised from the explicit Mother and Brett adapters, in that order, because the plan is
# deliberate about it: abstracting from one instance bakes in that instance's shape. With two
# built, the diff was three real differences — working directory, round budget, whether a clone
# is required — and everything else already derived from the role name. Those three now live in
# crew/manifest.yaml, so a new role is a manifest entry and a persona, not a copied file.
#
# The plan calls for one explicit adapter before a generic launcher, so the twelve steps are
# visible and a failure is attributable to a step rather than to "the launch". Every value is
# resolved from the repo under /opt/nostromo; nothing is typed at the prompt, because a
# hand-typed launch is not reproducible and the other six roles have to come from somewhere.
#
# Usage (as the role, on the Spark):  launch-role.sh <role> [--print]
#   --print   resolve and show the configuration, then exit without launching
set -euo pipefail

ROLE="${1:?usage: launch-role.sh <role> [--print]}"; shift
REPO="${NOSTROMO_REPO:-/opt/nostromo/nostromo-src}"
RUNTIME_BIN="${NOSTROMO_RUNTIME_BIN:-/opt/nostromo/runtime/bin}"
SECRETS="$HOME/.config/nostromo/secrets"
LOGDIR="${NOSTROMO_LOGDIR:-/opt/nostromo/logs/$ROLE}"
# Manifest picks the harness; NOSTROMO_HARNESS overrides it for an A/B run without a commit.
HARNESS="${NOSTROMO_HARNESS:-}"
MANIFEST="$REPO/crew/manifest.yaml"
ALLOWFILE="$REPO/crew/allowlist.yaml"
PERSONA="$REPO/crew/personas/$ROLE.md"
INSTRUCTIONS="$REPO/instructions.md"
BASE_PROMPT="$REPO/crew/prompts/base-$ROLE.md"

die() { echo "launch-$ROLE: $*" >&2; exit 1; }

# A role's identity is which uid is running, not which name is passed. Same guard as mint-token.sh.
[[ "$(id -un)" == "$ROLE" ]] || die "must run as $ROLE, not $(id -un)"

# The runtime is not on a login shell's PATH. Source the file install-base.sh wrote rather than
# re-deriving it here, so there is one definition of where the runtime lives.
#
# This matters twice over: buzz-acp spawns `buzz-agent` by name, AND the agent speaks by running
# `buzz` through its MCP shell tool — both live here. A missing PATH fails loudly for the first and SILENTLY for the second,
# which is a mute agent with a healthy-looking process. Hand-launching hid this by inheriting an
# interactive shell's PATH.
ENV_SH="${NOSTROMO_ENV:-/opt/nostromo/runtime/env.sh}"
[[ -r "$ENV_SH" ]] || die "missing $ENV_SH — was install-base.sh run on this host?"
# shellcheck source=/dev/null
source "$ENV_SH"
# ---- small YAML readers -------------------------------------------------------------------
# The manifest is deliberately flat. Parsing it with awk keeps this script dependency-free on a
# box where a missing python module at launch time would read as "the agent is down".
yaml_top() {  # yaml_top <section> <key>
  awk -v s="$1" -v k="$2" '
    /^[a-z_]+:/ { ins = ($0 ~ "^" s ":") }
    ins && $1 == k":" { print $2; exit }' "$MANIFEST"
}
yaml_agent() {  # yaml_agent <key>   (under agents: <ROLE>:)
  awk -v r="$ROLE" -v k="$1" '
    /^agents:/ { ina = 1; next }
    ina && /^  [a-z]+:/ { role = $1; sub(":", "", role) }
    ina && role == r && $1 == k":" { print $2; exit }' "$MANIFEST"
}
yaml_agent_text() {  # yaml_agent_text <key> — the whole value, for the one field made of words
  awk -v r="$ROLE" -v k="$1" '
    /^agents:/ { ina = 1; next }
    ina && /^  [a-z]+:/ { role = $1; sub(":", "", role) }
    ina && role == r && $1 == k":" { sub("^[[:space:]]*" k ":[[:space:]]*", ""); print; exit }' "$MANIFEST"
}

for f in "$MANIFEST" "$ALLOWFILE" "$PERSONA" "$INSTRUCTIONS" "$BASE_PROMPT"; do
  [[ -r "$f" ]] || die "missing or unreadable: $f  (run deploy-spark.sh from the Mac)"
done

[[ -n "$HARNESS" ]] || HARNESS="$(yaml_agent harness)"
case "$HARNESS" in buzz-agent|goose|claude-agent-acp|codex-acp|gemini-acp) ;; *) die "unsupported harness '$HARNESS'" ;; esac

for b in buzz-acp "$HARNESS" buzz-dev-mcp buzz; do
  command -v "$b" >/dev/null 2>&1 || die "$b is not on PATH after sourcing $ENV_SH"
done

# ---- §13.2.4 stable key, §13.2.3 secret file ------------------------------------------------
KEYFILE="$SECRETS/buzz.key"
PUBFILE="$SECRETS/buzz.pubkey"
[[ -r "$KEYFILE" ]] || die "no key at $KEYFILE"
MODE="$(stat -c '%a' "$KEYFILE")"
[[ "$MODE" == "600" ]] || die "$KEYFILE is mode $MODE, must be 600"

MANIFEST_PUB="$(yaml_agent buzz_pubkey)"
STORED_PUB="$(tr -d '[:space:]' < "$PUBFILE" 2>/dev/null || true)"
[[ -n "$MANIFEST_PUB" ]] || die "no buzz_pubkey for $ROLE in the manifest"
# Compare the STORED pubkey to the manifest rather than deriving it from the secret: deriving it
# would put the private key in argv, and /proc/<pid>/cmdline is world-readable. Derivation was
# verified when the key was minted and again by backup-crew-keys.sh.
[[ "$STORED_PUB" == "$MANIFEST_PUB" ]] \
  || die "identity mismatch — $PUBFILE is ${STORED_PUB:-empty}, manifest says $MANIFEST_PUB"

# ---- per-role shape, from the manifest -------------------------------------------------------
# Three values that genuinely differ between roles. Everything else derives from $ROLE.
WORKDIR="$(yaml_agent workdir)"
WORKDIR="${WORKDIR/#\~/$HOME}"
[[ -n "$WORKDIR" ]] || die "no workdir for $ROLE in the manifest"
# A pinned model and the family it is supposed to belong to must agree. Dallas reviews with a
# different provider/model family from the roles whose work Dallas reviews — that is the design, not a
# preference — and a pin quietly changed to another family would defeat it while the manifest
# still claimed otherwise. Documentation that can drift from what runs is documentation that lies.
MODEL_FAMILY="$(yaml_agent model_family)"
PINNED="$(yaml_agent model)"
# Told to the role in its resolved prompt, so "what is your backing model?" has a true answer: on
# 2026-10-01 Mother could only say "local inference", because nothing had ever told her.
MODEL_LABEL="$(yaml_agent_text model_label)"
if [[ -n "$MODEL_FAMILY" && -n "$PINNED" ]]; then
  [[ "$PINNED" == *"$MODEL_FAMILY"* ]] \
    || die "manifest says model_family=$MODEL_FAMILY but model=$PINNED — they disagree; change both or neither"
fi

REQUIRES_CLONE="$(yaml_agent requires_clone)"
MAX_ROUNDS="$(yaml_agent max_rounds)"
[[ -n "$MAX_ROUNDS" ]] || die "no max_rounds for $ROLE in the manifest"

# How a mention arriving mid-turn is handled, decided by whether the harness can actually be steered.
# Measured at initialize, not assumed: buzz-agent reports steering_supported=false, codex-acp and
# claude-agent-acp both report true. Given false, `steer` degrades to a non-cancelling steer ack and
# silently drops the mention — which is why every role was pinned to `queue`. But `queue` holds the
# owner's reply until the current turn ends, so on a harness that can steer, a mid-task answer to
# the agent's own question waits for the task it was meant to redirect. Per-harness, overridable.
case "$(yaml_agent event_handling)" in
  "") case "$HARNESS" in
        codex-acp|claude-agent-acp) EVENT_HANDLING=steer ;;
        *)                          EVENT_HANDLING=queue ;;
      esac ;;
  *)  EVENT_HANDLING="$(yaml_agent event_handling)" ;;
esac

# What actually bounds a turn. max_rounds only reaches buzz-agent — for the ACP adapters nothing
# consumed it, while the startup banner printed it as though it were in force, so those roles were
# running with no declared bound but a stated one. These are the real limits: an absolute wall-clock
# cap, and a silence timeout so a wedged turn dies visibly instead of holding the slot for hours.
TURN_DURATION="${NOSTROMO_TURN_DURATION:-$(yaml_agent max_turn_duration)}"
: "${TURN_DURATION:=7200}"
IDLE_TIMEOUT="${NOSTROMO_IDLE_TIMEOUT:-$(yaml_agent idle_timeout)}"
: "${IDLE_TIMEOUT:=600}"
# What one turn may cost, in dollars, for a metered role that has a limit. turn-limit then runs the harness and
# stops the role past it: see there. One worker, because the limit counts everything the role spends as one turn's
# (it is buzz-acp's default, but BUZZ_ACP_AGENTS could change it).
MAX_TURN_USD="$(yaml_agent max_turn_usd)"
TURN_LIMIT=()
if [[ -n "$MAX_TURN_USD" ]]; then
  [[ "$MAX_TURN_USD" =~ ^[0-9]+(\.[0-9]+)?$ ]] || die "max_turn_usd '$MAX_TURN_USD' in the manifest is not an amount in dollars"
  TURN_LIMIT=("$REPO/infrastructure/spark/bin/turn-limit" "$ROLE" "$MAX_TURN_USD")
  [[ -x "${TURN_LIMIT[0]}" ]] || die "${TURN_LIMIT[0]} is not executable, and $ROLE has a limit per turn"
fi

# Session rotation. buzz-acp defaults to 0 — never rotate, only on MaxTokens/MaxTurnRequests — so an
# ACP session accumulates its whole transcript and re-sends it every turn. The 12-message channel
# context cap does not touch that: it bounds what is injected, not what the session has already
# said. On a metered role the cost of a turn therefore grows with how long the process has been up,
# and the only thing that ever reset Dallas's was me restarting him. Rotating drops accumulated
# context, which is the point; durable things belong in core memory, not in a session that outlives
# its usefulness.
TURNS_PER_SESSION="${NOSTROMO_TURNS_PER_SESSION:-$(yaml_agent max_turns_per_session)}"
: "${TURNS_PER_SESSION:=0}"

# How many earlier messages of a thread or DM go into a turn. Left unset, buzz-acp gives 12.
CONTEXT_MESSAGES="${NOSTROMO_CONTEXT_MESSAGES:-$(yaml_agent context_message_limit)}"
[[ "$CONTEXT_MESSAGES" =~ ^([0-9]{1,2}|100)?$ ]] || die "context_message_limit must be 0 to 100, not '$CONTEXT_MESSAGES'"
CONTEXT_ARG=()
[[ -n "$CONTEXT_MESSAGES" ]] && CONTEXT_ARG=(--context-message-limit "$CONTEXT_MESSAGES")

# How hard the model thinks before it acts. Left unset, an adapter uses its own default, and on
# Opus that default is deep: Dallas produced six times Ripley's CPU per turn while making under half
# her tool calls, and that CPU is the adapter parsing streamed thinking. Thinking bills as output.
# Applied via session/set_config_option against the adapter's advertised `thought_level` capability,
# and silently ignored by an adapter that does not advertise one — so it is safe to set anywhere.
EFFORT_LEVEL="${NOSTROMO_EFFORT_LEVEL:-$(yaml_agent effort_level)}"
EFFORT_ARG=()
[[ -n "$EFFORT_LEVEL" ]] && EFFORT_ARG=(--effort-level "$EFFORT_LEVEL")

# How provider sessions are scoped. buzz-acp defaults to `channel`: every topic in a channel shares
# one session, which accumulates until something rotates it. That is how a yes/no question came to
# cost four minutes — it paid the input cost of two days of unrelated PR review sitting in the same
# context. `thread` gives each canonical thread its own session; DMs stay conversation-scoped
# either way. Upstream ships `channel` so this can be canaried and rolled back without code, so it
# is per-role rather than a blanket default here.
SESSION_POLICY="${NOSTROMO_SESSION_POLICY:-$(yaml_agent session_policy)}"
SESSION_POLICY_ARG=()
[[ -n "$SESSION_POLICY" ]] && SESSION_POLICY_ARG=(--session-policy "$SESSION_POLICY")

# A fresh session once the role has sat idle this long. buzz-acp keeps each conversation's session
# only in its worker's memory and never reloads one (no session/load anywhere in it), and
# --idle-pool-sleep tears the worker pool down after that many seconds with nothing in flight and
# nothing queued. So the next message, in any thread or DM, starts a new session. Without it, a DM
# that arrives the morning after resumes yesterday's session: on 2026-10-04 Ripley's #1941 review
# re-sent the previous day's #1908 review on every one of its 11 calls ($0.90, peak 92K, one
# compaction), where a fresh session starts near 18K. Inside a working conversation nothing changes:
# the clock runs only while the role is wholly idle. It also ends the harness process overnight, so
# no connection is left open to go stale. 0 or unset disables it.
IDLE_POOL_SLEEP="${NOSTROMO_IDLE_POOL_SLEEP:-$(yaml_agent idle_pool_sleep_s)}"
IDLE_POOL_ARG=()
[[ -n "$IDLE_POOL_SLEEP" && "$IDLE_POOL_SLEEP" != 0 ]] \
  && IDLE_POOL_ARG=(--lazy-pool --idle-pool-sleep "$IDLE_POOL_SLEEP")


# ---- §13.2.5 relay, §13.2.6/7 inbound gate --------------------------------------------------
RELAY_URL="$(yaml_top relay url)"
OWNER_PUB="$(awk '$1 == "owner:" { print $2; exit }' "$ALLOWFILE")"
RESPOND_TO="$(yaml_agent respond_to)"
ALLOWLIST="$(awk -v r="$ROLE" '/^allowlists:/ { ina = 1; next } ina && $1 == r":" { print $2; exit }' "$ALLOWFILE")"
[[ -n "$RELAY_URL"  ]] || die "no relay.url in the manifest"
[[ -n "$OWNER_PUB"  ]] || die "no owner pubkey in $ALLOWFILE"
[[ -n "$ALLOWLIST"  ]] || die "no allowlist for $ROLE in $ALLOWFILE"
[[ -n "$RESPOND_TO" ]] || die "no respond_to for $ROLE in the manifest"

# NIP-OA owner attestation. Without it `buzz mem set` fails with "owner pubkey required", so the
# agent cannot write core memory — and buzz-acp injects an onboarding nudge every turn telling it
# to do exactly that, which it then cannot do. The tag is public (it proves owner->agent binding;
# acting as the agent still needs the agent's key), so it lives in the manifest. Mint it with
# infrastructure/buzz/bin/mint-auth-tags.py on the machine holding the owner key.
AUTH_TAG="$(yaml_agent buzz_auth_tag)"
AUTH_TAG="${AUTH_TAG%\'}"; AUTH_TAG="${AUTH_TAG#\'}"
# ${VAR:-default} yields the VALUE when VAR is set, so a :+/:- pair prints the tag itself.
AUTH_DESC="ABSENT — core memory will not persist"
[[ -n "$AUTH_TAG" ]] && AUTH_DESC="present, ${#AUTH_TAG} bytes"
if [[ -n "$AUTH_TAG" ]]; then
  export BUZZ_AUTH_TAG="$AUTH_TAG"
else
  echo "launch-$ROLE: WARNING no buzz_auth_tag in the manifest — core memory will not persist," >&2
  echo "launch-$ROLE:         and the harness nudges for one every turn. See mint-auth-tags.py." >&2
fi
# Keep each role's own Git identity. From block/buzz #7819/#8024, buzz-acp installs its own Git
# environment for every harness (GIT_CONFIG_* user.name/email as <pubkey>@<relay>, commit.gpgSign via
# git-sign-nostr), overriding the GitHub App bot identity provision-clone.sh sets in each clone: every
# commit would carry the wrong author and a signature GitHub can't verify. `user` keeps today's
# behaviour. Binaries before those PRs ignore it.
export BUZZ_GIT_IDENTITY=user


# ---- provider ---------------------------------------------------------------------------------
# Whatever the manifest says the provider is, assert it rather than trust it. On 2026-09-15 an
# OpenCode profile with no provider block silently served a turn from a hosted model, with no
# error anywhere and nothing in Ollama's journal. Fail closed instead.
PROVIDER="$(yaml_agent provider)"

# Every role logs buzz_acp at debug unless told otherwise. buzz-acp logs an admitted event, a finished
# turn and its 30 s relay ping at debug and none of them at info. A metered role needs them to be
# counted (a role nobody can count is a role nobody can budget). Every role needs them for B0's
# communication health signal (docs/specs/b0-health-signal.md), which reads them from the journal to
# tell a deaf or stuck role from an idle one. Local roles used to stay at info because their turns
# cost nothing; the owner moved them to debug on 2026-12-20 (D1), so Mother and Brett are watched too.
[[ -n "$PROVIDER" ]] || die "no provider for $ROLE in the manifest"
LOCAL_PROVIDER=""
case "$PROVIDER" in ollama|tensorfold) LOCAL_PROVIDER=1 ;; esac
: "${NOSTROMO_LOG_LEVEL:=debug}"

# ---- the Spark's mode (Operating Model §36) -------------------------------------------------------
# Crew local inference and counted SquadOps work never share the box. `crewctl mode counted` records
# the mode here and stops the local roles; this keeps them down through a restart or a reboot. Exit 75
# is the unit's do-not-restart status (nostromo@.service), so systemd leaves the role stopped instead
# of retrying it. Metered roles are unaffected: they run no inference on the box.
SPARK_MODE_FILE=/opt/nostromo/state/spark-mode
SPARK_MODE="$(cat "$SPARK_MODE_FILE" 2>/dev/null || echo development)"
if [[ -n "$LOCAL_PROVIDER" && "$SPARK_MODE" == counted ]]; then
  echo "launch-$ROLE: the Spark is in counted mode ($SPARK_MODE_FILE), so a local role stays down" >&2
  echo "launch-$ROLE: until \`crewctl mode development\`" >&2
  exit 75
fi

OLLAMA_URL="http://localhost:11434"
OLLAMA_TAG="$(yaml_agent ollama_tag)"
PROVIDER_KEY=""
MODEL_ID="$PINNED"
MODEL_VIA=""

case "$PROVIDER" in
  ollama)
    # Local inference. The constitution binds Mother and Brett to it: "A slow local model is not a
    # reason to use a cloud model." Assert the model is actually resident, or the first turn fails
    # inside a live channel rather than here.
    [[ -n "$OLLAMA_TAG" ]] || die "no ollama_tag for $ROLE in the manifest"
    curl -sf --max-time 5 "$OLLAMA_URL/api/tags" -o /tmp/.nostromo-tags.$$ \
      || die "Ollama is not answering on $OLLAMA_URL"
    python3 -c 'import json,sys; ms=[m["name"] for m in json.load(open(sys.argv[1]))["models"]]; sys.exit(0 if sys.argv[2] in ms else 1)' \
      /tmp/.nostromo-tags.$$ "$OLLAMA_TAG" || { rm -f /tmp/.nostromo-tags.$$; die "Ollama has no model tagged $OLLAMA_TAG"; }
    rm -f /tmp/.nostromo-tags.$$
    MODEL_ID="$OLLAMA_TAG"
    MODEL_VIA="$OLLAMA_URL/v1"
    ;;
  tensorfold)
    # Local inference on the squad's TensorFold (since 2026-10-13; squad-ops docs/ops/inference_engine.md).
    # OpenAI-shaped and keyed: the crew's key is its own labelled one, in the role's 600 file, never the
    # squad's deploy key ("Never borrow another agent's credential"). Assert that the server is up, that it
    # accepts the key, and that it serves the pinned id, or the first turn fails inside a live channel.
    TF_URL="$(yaml_top tensorfold url)"
    TF_HEALTH="$(yaml_top tensorfold health)"
    TF_CONTEXT="$(yaml_top tensorfold context_tokens)"
    TF_MAX_OUT="$(yaml_top tensorfold max_output_tokens)"
    [[ -n "$TF_URL" && -n "$TF_HEALTH" && -n "$TF_CONTEXT" && -n "$TF_MAX_OUT" ]] \
      || die "the manifest's tensorfold: block is incomplete (url, health, context_tokens, max_output_tokens)"
    [[ -n "$PINNED" ]] || die "no model for $ROLE in the manifest: a TensorFold role names the served id"
    PROVIDER_KEY="$SECRETS/tensorfold.key"
    [[ -r "$PROVIDER_KEY" ]] || die "no TensorFold key at $PROVIDER_KEY"
    kmode="$(stat -c '%a' "$PROVIDER_KEY")"
    [[ "$kmode" == "600" ]] || die "$PROVIDER_KEY is mode $kmode, must be 600"
    curl -sf --max-time 5 "$TF_HEALTH" >/dev/null || die "TensorFold is not answering on $TF_HEALTH"
    # The key reaches curl on stdin, never its command line: on this box every crew account can read
    # another process's arguments (/proc is mounted without hidepid). printf is a builtin, so the key
    # is never in an argv either.
    TF_REPLY="$(printf 'header = "Authorization: Bearer %s"\n' "$(cat "$PROVIDER_KEY")" \
      | curl -s --max-time 10 --config - -w '\n%{http_code}' "$TF_URL/models")" \
      || die "TensorFold did not answer $TF_URL/models"
    TF_CODE="${TF_REPLY##*$'\n'}"
    [[ "$TF_CODE" == 200 ]] || die "TensorFold refused $ROLE's key at $TF_URL/models (HTTP $TF_CODE)"
    printf '%s' "${TF_REPLY%$'\n'*}" | python3 -c 'import json,sys
ids=[m.get("id") for m in json.load(sys.stdin).get("data",[])]
sys.exit(0 if sys.argv[1] in ids else 1)' "$PINNED" \
      || die "TensorFold does not serve $PINNED (it lists another model, so the squad may have switched recipes)"
    MODEL_ID="$PINNED"
    MODEL_VIA="$TF_URL"
    ;;
  anthropic|openai)
    # Metered. The key is bytes on disk in the role's own 600 file — the same shape as its Nostr
    # key, and deliberately not an OAuth session: nothing to refresh, nothing interactive, so a
    # reboot is a non-event. Never in the repo, never in the environment of another role.
    #
    # "Use only your own provider boundary. Never borrow another agent's credential." Each metered
    # role has its own key and its own budget, so spend is attributable rather than pooled.
    PROVIDER_KEY="$SECRETS/$PROVIDER.key"
    [[ -r "$PROVIDER_KEY" ]] || die "no $PROVIDER key at $PROVIDER_KEY"
    kmode="$(stat -c '%a' "$PROVIDER_KEY")"
    [[ "$kmode" == "600" ]] || die "$PROVIDER_KEY is mode $kmode, must be 600"
    [[ -n "$PINNED" ]] || die "no model for $ROLE in the manifest — a metered role must pin one"
    ;;
  gemini)
    # The owner's existing Google subscription (Lambert), through the Gemini CLI's "Login with Google".
    # Signed in once by the owner — infrastructure/spark/bin/sign-in.sh <role>, from the Mac — and
    # cached in ~/.gemini/oauth_creds.json, which the CLI refreshes itself. No key anywhere.
    [[ "$HARNESS" == gemini-acp ]] || die "provider gemini needs the gemini-acp harness, not $HARNESS"
    GEMINI_CREDS="$HOME/.gemini/oauth_creds.json"
    [[ -r "$GEMINI_CREDS" ]] || die "no Google sign-in at $GEMINI_CREDS — from the Mac: infrastructure/spark/bin/sign-in.sh $ROLE"
    gmode="$(stat -c '%a' "$GEMINI_CREDS")"
    [[ "$gmode" == "600" ]] || die "$GEMINI_CREDS is mode $gmode, must be 600"
    ;;
  chatgpt)
    # A flat-rate ChatGPT subscription (Ash). No API key: Codex holds the owner's one-time sign-in
    # in ~/.codex/auth.json, which it refreshes itself. Interactive once, by the owner, through an SSH
    # tunnel: infrastructure/spark/bin/sign-in.sh <role>, from the Mac. Never by this script, which
    # must not wait on a login.
    [[ "$HARNESS" == codex-acp ]] || die "provider chatgpt needs the codex-acp harness, not $HARNESS"
    AUTH_JSON="$HOME/.codex/auth.json"
    [[ -r "$AUTH_JSON" ]] || die "no ChatGPT sign-in at $AUTH_JSON — from the Mac: infrastructure/spark/bin/sign-in.sh $ROLE"
    amode="$(stat -c '%a' "$AUTH_JSON")"
    [[ "$amode" == "600" ]] || die "$AUTH_JSON is mode $amode, must be 600"
    ;;
  *)
    die "unsupported provider '$PROVIDER' for $ROLE"
    ;;
esac

# ---- §13.2.1/2 prompt layering, §13.2.9 no MCP ----------------------------------------------
# §13.2.9: no MCP child tool. buzz-dev-mcp is a developer toolkit (shell, file read, atomic edit);
# it is the toolkit Brett works through: shell, read_file, str_replace, todo, view_image.
#
# Prompt layering, from `buzz-acp --help`:
#   <base>               --base-prompt-file. buzz-acp's compiled-in default is 18,239 characters
#                        of coding-agent brief — worktrees, AGENTS.md, git trailers, committing —
#                        for a role with edit/write denied and no repo. The delivery contract it
#                        does carry ("you MUST publish", "you MUST reply") sits ~80 lines deep,
#                        and Mother honoured it about half the time. base-<role>.md keeps that
#                        contract and puts it first, and keeps Engineering Discipline and
#                        Working in the Repo, which a verification role does need.
#
#                        Two removals are deliberate, not just trimming:
#                        - "Autonomy" told her to resolve questions herself and pick the safest
#                          option rather than surface them. Her job is escalating what is not
#                          hers to decide; that section argued against it every turn.
#                        - "publishing is optional and silence is usually correct" is true for an
#                          agent watching a busy channel. A crew member only ever runs because
#                          it was mentioned, so for it, silence is never the right answer.
#
#                        Never --no-base-prompt: that drops the CLI contract entirely and makes
#                        her mute, which is how she failed on 2026-09-15.
#
#                        NOTE: buzz-agent's reply guard (BUZZ_AGENT_REQUIRE_REPLY below) documents
#                        that it deliberately tolerates silence because the stock base prompt says
#                        "publishing is optional and silence is usually correct". base-<role>.md
#                        removes that line on purpose — she only ever runs when mentioned — so the
#                        guard and the prompt point the same way rather than against each other.
#
# Session size is NOT why she goes quiet. Delivery looked size-separated over four turns, but an
# owner-escalation on a fresh 10,087-token session failed too. The real split is who she is
# addressing: crew routing delivered 4/5, owner escalation 0/3. See the persona's escalation block.
#   <agent-instructions> --system-prompt-file, the persona
#   <team-instructions>  --team-instructions, the crew constitution
#
# NIP-AE core memory stays ON (buzz-acp's default). It is a signed kind:30174 on the relay — the
# same durable external storage the constitution asks for — and what a role writes there is
# readable under $LOGDIR, so it can be judged on evidence rather than assumed to be a risk.
TEAM_INSTRUCTIONS="$(cat "$INSTRUCTIONS")"

# No apostrophe inside a ${VAR:-text} here: bash takes it as an opening quote, and the launch ends.
cat <<INFO
launch-$ROLE: resolved configuration
  repo            $REPO @ $(python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r["commit"][:12], r["subject"])' "$REPO/RELEASE.json" 2>/dev/null || git -c safe.directory="$REPO" -C "$REPO" log --oneline -1 2>/dev/null || echo unknown)
  identity        $MANIFEST_PUB
  relay           $RELAY_URL
  respond-to      $RESPOND_TO ($(awk -F, '{print NF}' <<<"$ALLOWLIST") allowlisted + owner)
  base prompt     $BASE_PROMPT ($(wc -c <"$BASE_PROMPT") bytes, vs 18239 compiled-in)
                  + resolved paths appended at launch -> $LOGDIR/base-prompt.resolved.md
  persona         $PERSONA
  instructions    $INSTRUCTIONS ($(wc -c <"$INSTRUCTIONS") bytes)
  harness         $HARNESS + buzz-dev-mcp (shell, read_file, str_replace, todo, view_image)
  provider        $PROVIDER${PROVIDER_KEY:+  (key: $PROVIDER_KEY, contents never shown)}
  model           ${MODEL_ID}${MODEL_VIA:+  via $MODEL_VIA}
  turn limits     $([[ "$HARNESS" == "buzz-agent" ]] && echo "${NOSTROMO_MAX_ROUNDS:-$MAX_ROUNDS} rounds, " )${TURN_DURATION}s wall clock, ${IDLE_TIMEOUT}s idle$([[ -n "$MAX_TURN_USD" ]] && echo ", \$$MAX_TURN_USD")
  session         $([[ "$TURNS_PER_SESSION" == 0 ]] && echo "never rotates" || echo "rotates every $TURNS_PER_SESSION turns")
  effort          ${EFFORT_LEVEL:-adapter default}
  session scope   ${SESSION_POLICY:-channel (one session for every topic)}
  thread context  ${CONTEXT_MESSAGES:-12 (the harness default)} earlier messages
  idle reset      $([[ ${#IDLE_POOL_ARG[@]} -gt 0 ]] && echo "new sessions after ${IDLE_POOL_SLEEP}s wholly idle" || echo "none")
  mid-turn events $EVENT_HANDLING
  workdir         $WORKDIR
  logs            $LOGDIR
  auth tag        $AUTH_DESC
  runtime         $(dirname "$(command -v buzz-acp)")  (buzz: $(command -v buzz))
INFO

[[ "${1:-}" == "--print" ]] && exit 0

# ---- working directory ------------------------------------------------------------------------
# A role that verifies against real code works in its own clone; a router needs no files at all.
# A clone, not a git worktree: worktrees write metadata back into one shared bare repository,
# which would mean every role holding write access to the same directory.
if [[ "$REQUIRES_CLONE" == "true" ]]; then
  [[ -d "$WORKDIR/.git" ]] || die "no clone at $WORKDIR — run provision-clone.sh as $ROLE first"
else
  install -d -m 700 "$WORKDIR"
fi

# Logs a role can delete are not evidence. On 2026-09-16 this directory was created group-writable
# under group `nostromo`, which every role is a member of — so any role could have destroyed any
# other role's record, and Mother had a shell. The repo hit the same class of bug in a89dc91.
# Provisioned by root (create-role-accounts.sh); asserted here so a mis-provisioned role fails
# loudly at launch rather than logging into a directory its siblings can empty.
[[ -d "$LOGDIR" ]] || die "$LOGDIR does not exist — provision it as root, owner $ROLE, group nostromo, mode 2750"
LOGDIR_OWNER="$(stat -c '%U' "$LOGDIR")"
LOGDIR_MODE="$(stat -c '%a' "$LOGDIR")"
[[ "$LOGDIR_OWNER" == "$ROLE" ]] || die "$LOGDIR is owned by $LOGDIR_OWNER, must be $ROLE"
[[ "$LOGDIR_MODE" == "2750" ]] || die "$LOGDIR is mode $LOGDIR_MODE, must be 2750 (no group write)"

export XDG_DATA_HOME="$LOGDIR/xdg"
umask 007
install -d -m 2770 "$XDG_DATA_HOME" 2>/dev/null || true

# buzz-agent's provider, from the manifest rather than from whatever is in the environment.
# OPENAI_COMPAT_* is the OpenAI-compatible path; buzz-agent's own docs name Ollama as a target.
# The API key is required by the provider contract and ignored by Ollama — it is not a secret.
case "$HARNESS" in
  buzz-agent)
    export BUZZ_AGENT_PROVIDER=openai
    case "$PROVIDER" in
      tensorfold)
        export OPENAI_COMPAT_BASE_URL="$TF_URL"
        export OPENAI_COMPAT_MODEL="$PINNED"
        export OPENAI_COMPAT_API_KEY="$(cat "$PROVIDER_KEY")"
        # Both limits, always. buzz-agent asks for 65,536 completion tokens by default, the whole
        # window, and TensorFold refuses a prompt plus completion that overflow it with a 400 before
        # any token. The output cap is the squad agents' own (12,288). The context budget, where
        # buzz-agent hands off to a summary, leaves the rest of the window less a margin.
        export BUZZ_AGENT_MAX_OUTPUT_TOKENS="$TF_MAX_OUT"
        export BUZZ_AGENT_MAX_CONTEXT_TOKENS="$(( TF_CONTEXT - TF_MAX_OUT - 1248 ))"
        # The checkpoint's template defaults to its highest effort (xhigh) when none is named; the
        # squad's recipe runs at medium (parity_effort). Same here, unless overridden for a run.
        export BUZZ_AGENT_THINKING_EFFORT="${NOSTROMO_THINKING_EFFORT:-medium}"
        ;;
      *)
        export OPENAI_COMPAT_BASE_URL="$OLLAMA_URL/v1"
        export OPENAI_COMPAT_MODEL="$OLLAMA_TAG"
        export OPENAI_COMPAT_API_KEY=ollama-local-no-auth
        ;;
    esac
    # The reason for this harness. buzz-agent reminds the model when a turn is about to end with
    # no recognized `buzz messages send` — the failure that lost a third of Mother's answers under
    # OpenCode, and that reproduced on Goose. Advisory: two reminders, then the turn ends.
    export BUZZ_AGENT_REQUIRE_REPLY=1
    # That reminder goes quiet for the whole turn at the first `buzz messages send`, and the prompt asks for one
    # before anything else. On 2026-12-29 Brett twice ended a turn without the push and the report that the task
    # asked for. This lets the to-do list of the role's own tools object too: with a step still open, the model is
    # told to keep working, three times at most in a turn. The list also survives the summary a long turn is cut
    # down to. Buzz Desktop sets the same for this harness. The name is the one buzz-acp gives --mcp-command.
    export MCP_HOOK_SERVERS=buzz-dev-mcp
    # MAX_ROUNDS defaults to 0, meaning unlimited: Mother reached 48 rounds republishing one
    # answer before this was capped. The cap is silent when it fires — buzz-agent returns
    # StopReason::MaxTurnRequests and publishes nothing — so personas are told to leave evidence
    # on disk as they go.
    export BUZZ_AGENT_MAX_ROUNDS="${NOSTROMO_MAX_ROUNDS:-$MAX_ROUNDS}"
    HARNESS_ARGS=""
    ;;
  goose)
    [[ "$PROVIDER" == ollama ]] || die "the goose harness is wired for Ollama only, not $PROVIDER"
    export GOOSE_PROVIDER=ollama
    export GOOSE_MODEL="$OLLAMA_TAG"
    export OLLAMA_HOST="$OLLAMA_URL"
    # Unattended: Goose's permission flow is interactive (AllowOnce/DenyOnce/AlwaysDeny) and an
    # agent nobody is watching cannot answer a prompt. Capability comes from the wired MCP server.
    export GOOSE_MODE=auto
    # Goose has no equivalent of BUZZ_AGENT_REQUIRE_REPLY and cannot: it knows nothing about Buzz.
    # A turn ending without `buzz messages send` is silently lost — observed, not theorised.
    HARNESS_ARGS="acp"
    ;;
  gemini-acp)
    # Use the cached Google sign-in non-interactively; never wait on a browser.
    export GOOGLE_GENAI_USE_GCA=true
    export NO_BROWSER=true
    # The CLI refuses to work in a folder it has not been told to trust ("not running in a trusted
    # directory", 2026-10-03). This is the role's own read-only clone, so trust it — the documented
    # switch for headless use.
    export GEMINI_CLI_TRUST_WORKSPACE=true
    # Settings, written whole at every start like the Codex config: the manifest is the record.
    # Auto-update off, because a CLI that updates itself is not pinned (versions.lock); usage
    # statistics to Google off, because a crew role's work is not the vendor's telemetry.
    install -d -m 700 "$HOME/.gemini"
    cat > "$HOME/.gemini/settings.json.new" <<'GEMINI'
{
  "security": { "auth": { "selectedType": "oauth-personal" } },
  "privacy": { "usageStatisticsEnabled": false },
  "general": { "enableAutoUpdate": false, "enableAutoUpdateNotification": false }
}
GEMINI
    mv -f "$HOME/.gemini/settings.json.new" "$HOME/.gemini/settings.json"
    HARNESS_ARGS=""
    ;;
  claude-agent-acp|codex-acp)
    # Metered harnesses take their credential from the provider's standard variable. Read from the
    # role's own 600 file at launch and never written by us: not into the repo, not into a config
    # file, not into another role's environment. codex-acp does persist it, in ~/.codex/auth.json,
    # mode 600 in the role's 700 home (found 2026-10-02, there since 2026-09-18) — the same
    # protection as the file it came from, but a second copy to remember when rotating a key.
    if [[ "$PROVIDER" == "anthropic" ]]; then
      export ANTHROPIC_API_KEY="$(cat "$PROVIDER_KEY")"
      # The model, set where Claude Code itself reads it. buzz-acp's --model switches only to an id the
      # adapter lists at session/new, and claude-agent-acp 0.79.0 lists Claude Code's aliases (opus,
      # opus[1m], ...), not full ids — so "claude-opus-5-5" matched nothing, no switch was made, and
      # Dallas ran the adapter's default, claude-opus-5, from 2026-09-18 until this line (found
      # 2026-10-03 by token-report.sh, which prints the model the API recorded). ANTHROPIC_MODEL does
      # not depend on the adapter's list.
      if [[ -n "$PINNED" ]]; then export ANTHROPIC_MODEL="$PINNED"; fi
      # And no other model when the API refuses that one: Claude Code would pick one by itself.
      export CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK=1
      # Nor a CLAUDE.md, nor a memory of its own, both of which Claude Code would load by itself. squad-ops's CLAUDE.md
      # is for the owner's AI sessions: it says to branch from main, to merge and to deploy, and a role may do none of
      # that. What a role goes by is its persona, its prompt, and the AGENTS.md that the prompt sends it to.
      export CLAUDE_CODE_DISABLE_CLAUDE_MDS=1
      # Context controls, from the manifest, for the same reason as Codex's below: every model call sends the
      # session so far again. Without them Claude Code hands back 30,000 characters of a command's output and
      # 25,000 tokens of a file or of an MCP tool's answer, and summarizes the session near 400,000 tokens.
      CLAUDE_TOOL_LIMIT="$(yaml_agent claude_tool_output_token_limit)"
      CLAUDE_READ_LIMIT="$(yaml_agent claude_file_read_token_limit)"
      CLAUDE_COMPACT_LIMIT="$(yaml_agent claude_auto_compact_token_limit)"
      for v in "$CLAUDE_TOOL_LIMIT" "$CLAUDE_READ_LIMIT" "$CLAUDE_COMPACT_LIMIT"; do
        [[ -z "$v" || "$v" =~ ^[1-9][0-9]*$ ]] || die "Claude context limit '$v' in the manifest is not a whole number"
      done
      if [[ -n "$CLAUDE_TOOL_LIMIT" ]]; then
        export BASH_MAX_OUTPUT_LENGTH=$(( CLAUDE_TOOL_LIMIT * 4 ))  # it counts characters, about four to a token
        export MAX_MCP_OUTPUT_TOKENS="$CLAUDE_TOOL_LIMIT"
      fi
      if [[ -n "$CLAUDE_READ_LIMIT" ]]; then export CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS="$CLAUDE_READ_LIMIT"; fi
      if [[ -n "$CLAUDE_COMPACT_LIMIT" ]]; then
        (( CLAUDE_COMPACT_LIMIT >= 100000 )) || die "Claude Code takes no compaction limit under 100000, and the manifest says $CLAUDE_COMPACT_LIMIT"
        export CLAUDE_CODE_AUTO_COMPACT_WINDOW="$CLAUDE_COMPACT_LIMIT"
      fi
      # How long the provider keeps the session so far. With an API key Claude Code asks for five minutes, and a role
      # that waits longer, for a test run or for another role, pays to send all of it again.
      CLAUDE_CACHE_TTL="$(yaml_agent claude_prompt_cache_ttl)"
      case "$CLAUDE_CACHE_TTL" in
        "") ;;
        5m|1h) export CLAUDE_CODE_PROMPT_CACHE_TTL="$CLAUDE_CACHE_TTL" ;;
        *) die "claude_prompt_cache_ttl '$CLAUDE_CACHE_TTL' in the manifest is neither 5m nor 1h; Claude Code would ignore it" ;;
      esac
      # How long the role's session logs are kept. Claude Code deletes them after 30 days unless its settings say
      # otherwise. With it goes Claude Code's own signature, which it would put under the role's commits and pull
      # requests ("Co-Authored-By: Claude"). That is how the owner's AI sessions sign, and a role's work isn't theirs.
      # Only those two settings are changed. Whatever else the file holds stays, and a file that can't be
      # understood is left alone and the role doesn't start: its other settings would be lost, or not be in force.
      KEEP_LOGS_DAYS="$(yaml_agent keep_logs_days)"
      if [[ -n "$KEEP_LOGS_DAYS" ]]; then
        [[ "$KEEP_LOGS_DAYS" =~ ^[1-9][0-9]*$ ]] || die "keep_logs_days '$KEEP_LOGS_DAYS' in the manifest is not a number of days"
        python3 -I - "$HOME/.claude/settings.json" "$KEEP_LOGS_DAYS" <<'PY' || die "Claude Code's settings were left as they are; correct them, then start $ROLE again"
import json, math, os, shutil, sys
path, days = os.path.realpath(sys.argv[1]), int(sys.argv[2])
def once(pairs):  # Python would keep only the last of two entries with one name
    names = [name for name, _ in pairs]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"it has {json.dumps(name)} twice in one place")
    return dict(pairs)
def number(text):  # Python would take NaN and Infinity, which JSON doesn't have, and write 1e400 as Infinity
    if not math.isfinite(float(text)):
        raise ValueError(f"{text} is not a number that can be kept")
    return float(text)
try:
    try:
        with open(path, encoding="utf-8") as f:
            settings = json.load(f, object_pairs_hook=once, parse_float=number, parse_constant=number)
    except FileNotFoundError:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("it is not a JSON object")
    ours = {"cleanupPeriodDays": days, "attribution": False}
    if any(settings.get(name) != value for name, value in ours.items()):
        settings.update(ours)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.write("\n")
        if os.path.exists(path):
            shutil.copymode(path, path + ".new")
        os.replace(path + ".new", path)
except (OSError, ValueError) as error:
    sys.exit(f"{path}: {error}")
PY
      fi
    else
      # codex-acp advertises two ACP auth methods — `api-key` and `chat-gpt` — and the key is only
      # "the fallback API key used when the API-key auth method is selected". Setting the key alone
      # leaves the adapter unauthenticated: it answered every prompt with
      # "Agent reported error (code -32000): Authentication required" and buzz-acp requeued with
      # backoff forever. DEFAULT_AUTH_REQUEST selects the method without a client round-trip.
      if [[ "$PROVIDER" == "chatgpt" ]]; then
        # The subscription sign-in in ~/.codex/auth.json; no key in the environment at all.
        export DEFAULT_AUTH_REQUEST='{"methodId":"chat-gpt"}'
      else
        export OPENAI_API_KEY="$(cat "$PROVIDER_KEY")"
        export DEFAULT_AUTH_REQUEST='{"methodId":"api-key"}'
      fi
      # Nothing here has a browser, and a role must never be waiting on an interactive login.
      export NO_BROWSER=1
      # Pin the mode rather than inherit it. `agent` is already codex-acp's built-in default, so
      # this changes no behaviour today; it states the choice, and an unrecognised value silently
      # falls back to the default rather than failing, so the value is asserted below instead.
      #   read-only          workspace-write sandbox, every approval goes to a human
      #   agent              workspace-write sandbox, an automated reviewer approves
      #   agent-full-access  no sandbox at all
      # The manifest decides, because this is a containment decision and containment decisions
      # belong where the rest of a role's boundary is written down — not in an undocumented
      # systemd drop-in that only exists on one host. See docs/deviations.md DEV-010.
      # Context controls, from the manifest. Codex reads them only from $CODEX_HOME/config.toml
      # (codex-acp 1.12 has no flag or variable for them), so this file is written whole at every
      # start: the manifest is the record, and a hand edit here would be silently overwritten.
      # It holds no credential — the key stays in OPENAI_API_KEY above.
      CODEX_TOOL_LIMIT="$(yaml_agent codex_tool_output_token_limit)"
      CODEX_COMPACT_LIMIT="$(yaml_agent codex_auto_compact_token_limit)"
      for v in "$CODEX_TOOL_LIMIT" "$CODEX_COMPACT_LIMIT"; do
        [[ -z "$v" || "$v" =~ ^[0-9]+$ ]] || die "Codex context limit '$v' in the manifest is not a whole number"
      done
      install -d -m 700 "$HOME/.codex"
      {
        echo "# Written by launch-role.sh from crew/manifest.yaml at every start. Edits here are overwritten."
        [[ -n "$CODEX_TOOL_LIMIT" ]] && echo "tool_output_token_limit = $CODEX_TOOL_LIMIT"
        [[ -n "$CODEX_COMPACT_LIMIT" ]] && echo "model_auto_compact_token_limit = $CODEX_COMPACT_LIMIT"
        # The model in Codex's own setting too, not only buzz-acp's --model, which switches only to an
        # id the adapter lists — the gap that kept Dallas on the wrong model for two weeks.
        [[ -n "$PINNED" && "$PINNED" != "subscription-backed" ]] && echo "model = \"$PINNED\""
        # The effort here too: the adapter offers no such setting for a model that its Codex doesn't know, and
        # buzz-acp then drops --effort-level without a word.
        [[ -n "$EFFORT_LEVEL" ]] && echo "model_reasoning_effort = \"$EFFORT_LEVEL\""
        # No Responses WebSocket for the API-key roles. The built-in `openai` provider opens one
        # (wss://api.openai.com/v1/responses) and keeps it open between turns. On 2026-10-03 Ripley's
        # sat idle for 12 hours, something on the path dropped it without either end noticing, and
        # the next request went into it: nothing came back (`ss`: lastrcv 44,036 s, unacked,
        # retransmitting) until stream_idle_timeout_ms, 300 s by default, gave up and reconnected.
        # Codex sets no TCP keepalive on that socket, so the kernel's keepalive cannot catch it, and
        # the built-in provider cannot be overridden ("reserved built-in provider IDs"). So: the same
        # endpoint as a provider of our own, over plain HTTPS, whose pooled connections expire on
        # their own; and a 120 s idle timeout as the backstop. Measured the same night on Parker's
        # key: no WebSocket, and a three-call turn read 22,587 of 34,017 input tokens from the cache.
        # `name` stays the built-in's. ChatGPT sign-in (Ash) needs the built-in provider, and stays.
        if [[ "$PROVIDER" == "openai" ]]; then
          echo 'model_provider = "openai-http"'
          echo '[model_providers.openai-http]'
          echo 'name = "OpenAI"'
          echo 'base_url = "https://api.openai.com/v1"'
          echo 'env_key = "OPENAI_API_KEY"'
          echo 'wire_api = "responses"'
          echo 'supports_websockets = false'
          echo 'stream_idle_timeout_ms = 120000'
        fi
        true
      } > "$HOME/.codex/config.toml.new"
      mv -f "$HOME/.codex/config.toml.new" "$HOME/.codex/config.toml"

      export INITIAL_AGENT_MODE="${NOSTROMO_AGENT_MODE:-$(yaml_agent agent_mode)}"
      : "${INITIAL_AGENT_MODE:=agent}"
      case "$INITIAL_AGENT_MODE" in
        read-only|agent|agent-full-access) ;;
        *) die "INITIAL_AGENT_MODE='$INITIAL_AGENT_MODE' is not a codex-acp mode id; it would be" \
               "silently ignored and the default used instead" ;;
      esac

      # The first two modes build their sandbox with bubblewrap. On Ubuntu 24.04 that fails outright
      # unless bwrap has an AppArmor profile (infrastructure/spark/apparmor/usr.bin.bwrap), and it
      # fails in the worst possible way: the adapter marks the tool call "denied" then "failed",
      # tells the agent nothing it can act on, and the agent finishes the turn believing the command
      # ran. Ripley composed a correct `buzz messages send`, published nothing, and reported success
      # to herself. Nothing reached the journal; only the ACP capture showed it.
      #
      # So assert it here, before a single token is spent. A role that cannot run a command is not
      # degraded, it is broken, and it should say so where someone will see it.
      if [[ "$INITIAL_AGENT_MODE" != "agent-full-access" ]]; then
        command -v bwrap >/dev/null \
          || die "$HARNESS needs bubblewrap for its '$INITIAL_AGENT_MODE' sandbox; bwrap is not on PATH"
        bwrap --ro-bind / / --unshare-user /bin/true 2>/dev/null \
          || die "bubblewrap cannot build a sandbox as $ROLE, so every shell command this role runs" \
                 "would be refused before it starts. Install the AppArmor profile:" \
                 "from a root-owned clone \"\$C\" (docs/runbooks/deployment.md):" \
                 "sudo install -m 644 \"\$C/infrastructure/spark/apparmor/usr.bin.bwrap\"" \
                 "/etc/apparmor.d/usr.bin.bwrap && sudo apparmor_parser -r /etc/apparmor.d/usr.bin.bwrap"
      fi
    fi
    # These agents take the model through buzz-acp rather than an env var of their own.
    HARNESS_ARGS=""
    ;;
  *)
    die "unsupported harness '$HARNESS' for $ROLE"
    ;;
esac

# NOSTROMO_ACP_TRACE=1 routes the agent's stdio through acp-tee.sh, capturing the full JSON-RPC
# stream — including assistant text that is never published. Off by default: it inserts two
# processes into the protocol's critical path, and an agent that works is worth more than one we
# can fully read. Turn it on to diagnose a turn, off again afterwards.
# buzz-agent reads its model from the environment; the ACP adapters take it from buzz-acp.
MODEL_ARG=()
[[ "$HARNESS" != "buzz-agent" && "$HARNESS" != "goose" && -n "$PINNED" && "$PINNED" != "subscription-backed" ]] \
  && MODEL_ARG=(--model "$PINNED")
# Optional, and only meaningful for adapters that implement session/set_config_option. Left unset
# unless the manifest asks for it, because buzz-acp's own default is bypass-permissions and
# guessing at an adapter's permission semantics is how a role ends up unable to read anything.
PERMISSION_ARG=()
PERM="$(yaml_agent permission_mode)"
[[ -n "$PERM" ]] && PERMISSION_ARG=(--permission-mode "$PERM")

# buzz-acp logs nothing per-turn at its default buzz_acp=info: startup, then silence, whether it is
# working or dropping every event on the floor. When a role goes quiet the journal cannot say
# whether the mention arrived, was gated, or was dispatched and lost — which is the difference
# between a relay problem, an allowlist problem and a harness problem. Raise it to see the
# dispatch path. Off by default; debug is noisy and most of it is only interesting when something
# is wrong.
#
# `warn` first, for every other target. buzz-acp's default filter is `buzz_acp=info`, and its
# warnings under its own custom targets (pool::prompt, pool::session, pool::model, pool::metrics,
# canvas::fetch and others: 45 warn/error sites at cc28660) matched no directive and were dropped.
# The per-turn 403 was one of them: the relay refusing the NIP-AM turn metric (kind:44200), whose own
# warning, "NIP-AM: publish failed", never reached the journal. B0's health signal has to tell a
# refused metric from a refused reply, and it can only do that if the warning is logged.
#
# buzz-agent keeps no log of its own, so for its roles the journal also gets what the model said between and
# after its commands (acp::stream), the names of the tools it used (acp::tool: no command, no output) and
# each turn's start and end (pool::prompt). Without them nobody could say why Brett stopped on 2026-12-29.
# Its reasoning (acp::thought) stays out. comms-watch passes over the first two: a model can write any words.
SPEECH=""
[[ "$HARNESS" == buzz-agent ]] && SPEECH=",acp::stream=info,acp::tool=info,pool::prompt=info"
export RUST_LOG="warn,buzz_acp=${NOSTROMO_LOG_LEVEL:-info}${SPEECH:-}"
echo "launch-$ROLE: log level $RUST_LOG" >&2

AGENT_CMD="$HARNESS"
# The present claude-agent-acp refuses the version of the protocol that buzz-acp offers. This offers it the older one.
[[ "$HARNESS" == claude-agent-acp ]] && AGENT_CMD="$REPO/infrastructure/spark/acp-v1/claude-agent-acp"
AGENT_ARGS=()
[[ -n "$HARNESS_ARGS" ]] && AGENT_ARGS=(--agent-args "$HARNESS_ARGS")
if [[ -n "${NOSTROMO_ACP_TRACE:-}" ]]; then
  TEE="$REPO/infrastructure/spark/bin/acp-tee.sh"
  [[ -x "$TEE" ]] || die "NOSTROMO_ACP_TRACE set but $TEE is not executable"
  TRACED="$AGENT_CMD"
  AGENT_CMD="$TEE"
  # One value per --agent-args flag: buzz-acp collects them into a Vec, it does not split on
  # whitespace. Passing "$LOGDIR $HARNESS" as one value handed the tee a single argument and no
  # agent command at all.
  AGENT_ARGS=(--agent-args "$LOGDIR" --agent-args "$TRACED")
  [[ -n "$HARNESS_ARGS" ]] && AGENT_ARGS+=(--agent-args "$HARNESS_ARGS")
  echo "launch-$ROLE: ACP tracing ON — stdio captured to $LOGDIR/acp/" >&2
fi

# SquadOps materialises run roots under /tmp/squadops unless told otherwise. That path is shared
# by every Unix user on this box and is already owned by the owner's account from their own runs,
# so a role cannot write it: 109 tests failed on a PermissionError that surfaced as "coroutine
# raised StopIteration" (wp4-worktrees evidence). A root per role also stops two roles colliding.
export SQUADOPS_RUN_ROOT="${SQUADOPS_RUN_ROOT:-$HOME/.cache/squadops/runs}"
mkdir -p "$SQUADOPS_RUN_ROOT"

export BUZZ_PRIVATE_KEY="$(cat "$KEYFILE")"
export BUZZ_RELAY_URL="$RELAY_URL"

# Start in the working directory. systemd sets no WorkingDirectory for these units, so without this
# the role begins at / and has to reconstruct its own checkout path from a prompt. Ripley did
# exactly that, expanded `~` to /root, hit EACCES, and correctly refused to work around a denied
# command — turning a wrong guess into a blocked review. The launcher already knows this path and
# asserted a .git in it twenty lines ago; there is no reason for the agent to guess.
cd "$WORKDIR" || die "cannot enter $WORKDIR"

# The base prompt is a checked-in file plus the handful of facts only the launcher knows. Written to
# the role's own log directory rather than /tmp: PrivateTmp=yes gives this unit a private /tmp that
# a debugging human cannot see, and this file is worth reading when a role is confused about where
# it is. Paths only — never a credential, and never the contents of one.
RESOLVED_PROMPT="$LOGDIR/base-prompt.resolved.md"
{
  cat "$BASE_PROMPT"
  cat <<RESOLVED

## Where you are, resolved at launch

Do not infer these. They were resolved by the launcher from \`crew/manifest.yaml\` and asserted
before you started; they are correct, and a path you derive yourself is not.

| | |
|---|---|
| Your role | \`$ROLE\` |
| Your model | $MODEL_LABEL (\`${MODEL_ID}\`) |
| Your Unix account | \`$ROLE\` — you are not root, and \`~\` is \`$HOME\` |
| Your working directory | \`$WORKDIR\` — your shell already starts here |
| Crew configuration (read-only) | \`$REPO/crew/\` |
| The constitution | \`$REPO/instructions.md\` |
| Your log directory | \`$LOGDIR\` |

A path that does not exist, or that you cannot read, is a mistake in the path — not a policy
denial and not a reason to stop. Run \`pwd\` and \`git rev-parse --show-toplevel\` and try again
before you report BLOCKED. Report BLOCKED when something you were *permitted* to do failed, or
when you need a decision only the owner can make.
RESOLVED
} > "$RESOLVED_PROMPT"

# A local role never expands to multiple workers through an inherited environment override, and neither does one
# with a limit per turn.
ONE_WORKER_ARG=()
[[ -n "$LOCAL_PROVIDER" || -n "$MAX_TURN_USD" ]] && ONE_WORKER_ARG=(--agents 1)

# exec, so the process this script starts is the process a supervisor will later watch and signal.
exec ${TURN_LIMIT[@]+"${TURN_LIMIT[@]}"} buzz-acp \
  ${ONE_WORKER_ARG[@]+"${ONE_WORKER_ARG[@]}"} \
  --agent-command "$AGENT_CMD" ${AGENT_ARGS[@]+"${AGENT_ARGS[@]}"} \
  --mcp-command buzz-dev-mcp \
  --agent-owner "$OWNER_PUB" \
  --respond-to "$RESPOND_TO" \
  --respond-to-allowlist "$ALLOWLIST" \
  --allowed-respond-to owner-only,allowlist \
  --base-prompt-file "$RESOLVED_PROMPT" \
  ${MODEL_ARG[@]+"${MODEL_ARG[@]}"} \
  ${PERMISSION_ARG[@]+"${PERMISSION_ARG[@]}"} \
  --system-prompt-file "$PERSONA" \
  --team-instructions "$TEAM_INSTRUCTIONS" \
  --session-title "$ROLE" \
  --multiple-event-handling "$EVENT_HANDLING" \
  --max-turn-duration "$TURN_DURATION" \
  --idle-timeout "$IDLE_TIMEOUT" \
  --max-turns-per-session "$TURNS_PER_SESSION" \
  ${CONTEXT_ARG[@]+"${CONTEXT_ARG[@]}"} \
  ${EFFORT_ARG[@]+"${EFFORT_ARG[@]}"} \
  ${SESSION_POLICY_ARG[@]+"${SESSION_POLICY_ARG[@]}"} \
  ${IDLE_POOL_ARG[@]+"${IDLE_POOL_ARG[@]}"}
