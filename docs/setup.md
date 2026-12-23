# Setup and configuration

How to install this fork, start the Harness, and configure models and limits.
For what the system does, see the [README](../README.md), the
[usage guide](guide.md) and the [architecture guide](architecture.html).

## Prerequisites

| Dependency | Purpose | Install |
|------------|---------|---------|
| Python 3.11+ | Pipeline runtime | [python.org](https://www.python.org/downloads/) or conda |
| `pyyaml` | Config parsing | `pip install pyyaml` |
| [Claude CLI](https://code.claude.com/docs/en/setup) | LLM backend | `curl -fsSL https://claude.ai/install.sh \| bash` (macOS/Linux/WSL) |
| [Codex CLI](https://github.com/openai/codex) | LLM backend | `npm install -g @openai/codex` |
| [Google Antigravity CLI](https://antigravity.google/download) | LLM backend | `curl -fsSL https://antigravity.google/cli/install.sh \| bash` (macOS/Linux) |

You need at least one model CLI installed. Install only the ones you plan to use — every agent role in `config.yaml` can be set to `"claude"`, `"codex"`, or `"gemini"`.

The configuration prioritizes capability for mathematical proof search. Model selections were checked against official documentation on **December 6, 2026**:

| Provider | Selected model | Reasoning |
|----------|----------------|-----------|
| Codex | [GPT-6.2 Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra) (`gpt-6.2-astra`), OpenAI's most capable model | `ultra` in Codex CLI |
| Claude | [Claude Fable 5.2](https://platform.claude.com/docs/en/models/fable-5-2/overview) (`claude-fable-5-2`), Anthropic's choice for demanding reasoning | Adaptive thinking at `max` effort |
| Gemini | [Gemini 4 Carbon](https://aistudio.google.com/docs/latest-model) (`gemini-4-carbon`), selected for complex reasoning | `HIGH` |

All shipped agent roles use Codex and inherit its global model and reasoning setting. Change an agent's `provider` to use Claude or Gemini. These are provider-specific choices for this workflow, not a measured ranking on QED's problems. Fable 5.2 requires [Claude Code 2.1.321 or later](https://code.claude.com/docs/en/model-config).

## Install on Windows

You need [Git for Windows](https://git-scm.com/download/win) (QED runs `run.sh`
through its Git Bash, never WSL's `bash.exe`), Python 3.11 or later, and at
least one model CLI. Node.js is needed only to install the Codex CLI or to
rebuild the interface; the built interface is committed in `ui/web/dist`.

```powershell
git clone https://github.com/brunobrunobrews/QED.git
cd QED
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r ui\requirements.txt
```

The launchers always use `.venv\Scripts\python.exe`, set `PYTHONUTF8=1`, and
clear `ANTHROPIC_API_KEY` so Claude uses your subscription login. Then install
the model CLIs you plan to use:

```powershell
irm https://claude.ai/install.ps1 | iex   # Claude Code
npm install -g @openai/codex              # Codex
```

For Gemini, install the [Antigravity CLI](https://antigravity.google/download)
for your platform. Then complete [Track 1](#track-1-api-access) or
[Track 2](#track-2-subscription-access) for each provider. The default
configuration needs only Codex.

### macOS and Linux

The pipeline and the Harness also run on macOS and Linux:

```bash
git clone https://github.com/brunobrunobrews/QED.git && cd QED
python3.11 -m venv .venv && source .venv/bin/activate
python -m pip install -r ui/requirements.txt
export QED_PYTHON="$(python -c 'import sys; print(sys.executable)')"
python ui/server.py            # the Harness on http://localhost:8501
```

Without `QED_PYTHON`, `run.sh` and `run_verifier.sh` prefer `.venv/bin/python`,
then the Conda environment `agent`.

## Start the Harness

Double-click `start_ui.cmd`, or run `.\start_ui.ps1`. The Harness opens on
<http://localhost:8501>; `start_eva_ui.cmd` opens the same app with the EVA
theme, and the theme switch at the bottom of the sidebar changes it at any
time.

1. **New project**: paste the problem statement in LaTeX.
2. Choose **Hybrid**, **Tight**, or **Loose** mode, **Auto** or **HITL** approval, the
   models and the limits in the composer bar, then start the run.
3. Follow it in **Overview** (stages and the Editorial Brief **Research Map** with
   Active Proof Tracks in Hybrid), **Routes** (strategy map in Tight mode), **Proof**,
   **Board** (Slack-style channels separating discussions from turn logs), and
   **Activity** (including the live **Flow** visualizer). Type in the composer to guide
   colleagues, or `@` a specific agent.
4. **Stop** offers Safe Stop, Safe Stop Now (also requests prompt wrap-up)
   and Immediate Stop. **Continue** resumes from the last checkpoint.

The run is a separate process: closing the browser or the server never stops
it. Each project is one folder under `ui/proof_runs/`. The React 19 app served
by `ui/server.py` is the sole interface (the earlier Streamlit app was retired).

## Run from a terminal

Write the problem in `problem/problem.tex`, then:

```powershell
.\run_qed.ps1                                          # problem\problem.tex -> proof_output\
.\run_qed.ps1 run.sh path\to\problem.tex path\to\output
```

`run_qed.ps1` runs `run.sh` through Git Bash with the project's Python; on
macOS and Linux run `bash run.sh` directly. The input is a LaTeX problem
statement:

```latex
\begin{problem}
Let $f: [0,1] \to \mathbb{R}$ be a continuous function satisfying
$f(0) = f(1) = 0$ and $f(x) > 0$ for all $x \in (0,1)$.
Prove that there exists $c \in (0,1)$ such that
\[
  \frac{f'(c)}{f(c)} = \frac{1}{1-c}.
\]
\end{problem}
```

The proof is written to `<output>/proof.md`. For Medium and Hard problems a
summary of the effort goes to `<output>/proof_effort_summary.md`; Easy
problems skip it (see [How it works](guide.md#how-it-works)).

## Runtime Checks

Run this from the repository root (on Windows, `.venv\Scripts\python.exe` in place of `python`):

```bash
# Prompt/config checks plus a short live request for each distinct pipeline configuration
python code/smoke_test.py --config config.yaml
```

The live check requires authenticated model CLIs and consumes model usage. It runs automatically before `run.sh` starts the proof pipeline. Roles with the same settings share one request. During that request, Claude, Codex and Gemini each read a random value from a temporary file and write it to a second file. QED verifies the contents and removes the temporary directory. A missing or incorrect copy stops startup. On Windows, Codex also checks the project directory locally before making a model call.

## Configuration

Choose an authentication track for each provider you use. **Both tracks run through the model CLIs.** API access uses API credentials and provider billing; subscription access reuses a CLI account login and its allowance or usage credits. Model access and limits depend on that account.

The snippets below update the corresponding sections of `config.yaml`; keep the remaining settings. All shipped agents use Codex. To enable Claude or Gemini, change the relevant agent's `provider` and remove incompatible per-agent model overrides, as described under [Per-Agent Model Selection](#per-agent-model-selection).

### Track 1: API access

**Codex / OpenAI API**

Create an API key in the [OpenAI Platform](https://platform.openai.com/api-keys), then authenticate Codex with it:

```bash
export OPENAI_API_KEY="your-openai-api-key"
printenv OPENAI_API_KEY | codex login --with-api-key
codex login status  # Confirm API-key authentication
```

Keep the model configuration below. QED reuses Codex's saved credentials; it does not read an OpenAI API key from `config.yaml`.

```yaml
codex:
  model: "gpt-6.2-astra"
  reasoning_effort: "ultra"
```

These calls are billed to your OpenAI Platform account separately from a ChatGPT subscription. See the [official OpenAI authentication documentation](https://learn.chatgpt.com/docs/auth).

**Claude / Anthropic API**

Create a key in the [Claude Console](https://platform.claude.com/) and set:

```yaml
claude:
  provider: "api_key"
  api_key:
    model: "claude-fable-5-2"
    key: "your-anthropic-api-key"
```

QED passes this key to Claude Code as `ANTHROPIC_API_KEY`. Leave `key` empty to use an exported `ANTHROPIC_API_KEY`. API usage uses your Anthropic API account. See [Claude Code authentication](https://code.claude.com/docs/en/authentication).

**Gemini API**

Create a key in [Google AI Studio](https://aistudio.google.com/apikey). Use [Antigravity CLI 1.5.8 or later](https://antigravity.google/docs/changelog/?tab=cli) and set `"modelProvider": "gemini"` in `~/.gemini/antigravity-cli/settings.json`. Then set:

```yaml
gemini:
  model: "gemini-4-carbon"
  thinking_level: "HIGH"
  api_key: "your-gemini-api-key"
```

QED passes this key as `GEMINI_API_KEY`. Leave `api_key` empty to use an exported key. API quotas and billing apply independently of Google AI subscription access. See [Antigravity CLI authentication](https://antigravity.google/docs/install/).

QED redacts configured API keys from new run snapshots and startup logs. Keep configuration files and older run outputs private.

**Optional: Claude through AWS Bedrock**

For AWS-billed access, configure credentials, model access, and a supported region in your AWS profile or `AWS_REGION`, following the [Claude Code Bedrock guide](https://code.claude.com/docs/en/amazon-bedrock):

```yaml
claude:
  provider: "bedrock"
  bedrock:
    model: "global.anthropic.claude-fable-5-2"
    aws_profile: "default"
```

QED sets `CLAUDE_CODE_USE_BEDROCK=1` and `AWS_PROFILE`. Use the Bedrock-specific model ID above for any Claude per-agent overrides too. Fable 5.2 requires the [AWS data-retention opt-in](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-fable-5-2.html) (`aws_review`).

### Track 2: Subscription access

**Codex / ChatGPT subscription**

**QED can use GPT-6.2 Astra through your ChatGPT/Codex subscription without an OpenAI API key**, provided your account and workspace have model access. Sign in through Codex:

```bash
codex login         # Sign in with ChatGPT in the browser
codex login status  # Confirm: Logged in using ChatGPT
```

If switching from a saved API-key login, run `codex logout` before signing in again. Use the same model settings as the API track:

```yaml
codex:
  model: "gpt-6.2-astra"
  reasoning_effort: "ultra"
```

The pipeline and standalone verifier both call `codex exec` and reuse that login. Usage follows your Codex allowance and applicable credits. See the [official OpenAI authentication documentation](https://learn.chatgpt.com/docs/auth).

**Claude subscription**

Sign in to Claude Code with your eligible Claude account:

```bash
unset ANTHROPIC_API_KEY
claude
```

Use `/login` to select the subscription account and `/status` to confirm the active authentication. Remove conflicting API or cloud-provider overrides from your shell or Claude settings if needed. Then set:

```yaml
claude:
  provider: "subscription"
  subscription:
    model: "claude-fable-5-2"
```

No Anthropic API key is needed for this route. Fable access depends on your plan and may use paid usage credits; QED's non-interactive calls can consume those credits without an interactive consent prompt. See [Claude authentication](https://code.claude.com/docs/en/authentication) and [Fable usage credits](https://code.claude.com/docs/en/model-config#fable-and-usage-credits).

**Gemini / Google account or subscription**

Start Antigravity CLI and sign in with the account associated with your subscription. If switching from API-key access, remove `modelProvider` from `~/.gemini/antigravity-cli/settings.json` first.

```bash
agy
agy models
```

Then set:

```yaml
gemini:
  model: "gemini-4-carbon"
  api_key: ""
  thinking_level: "HIGH"
```

Antigravity headless calls can reuse a cached Google login. Carbon requires an eligible account, such as paid Google AI Pro or Ultra. See [Google model availability](https://antigravity.google/docs/models/).

### Model versions and reasoning (both tracks)

The selected models are listed under [Prerequisites](#prerequisites). Authentication changes how requests are authorized and billed; each agent still inherits its model settings from `config.yaml` unless overridden.

For Claude Fable 5.2, use Claude Code **2.1.321 or later**. Update an existing native installation:

```bash
claude update
claude --version
```

QED sets `CLAUDE_CODE_EFFORT_LEVEL` from `claude.reasoning_effort` (default configuration: `max`). For other installation methods, follow the [Claude setup guide](https://code.claude.com/docs/en/setup). See [Claude model and effort configuration](https://code.claude.com/docs/en/model-config).

For Codex, update with `npm install -g @openai/codex@latest` if your CLI does not support `ultra`. Codex can delegate work to subagents at `ultra` effort. If you request `ultra` on a known model with a lower limit, QED uses that model’s maximum. See [Codex models and reasoning](https://learn.chatgpt.com/docs/models#know-when-to-use-max-or-ultra).

After completing either track, run the [Runtime Checks](#runtime-checks), then use the shared [UI](#start-the-harness), [terminal](#run-from-a-terminal), or [standalone verifier](#standalone-proof-verifier) instructions above. The live check consumes usage under the authentication method you selected.

### Shared research tools

Tight and Loose agents, including their helpers, can run Python and share findings through SQLite. Each project has its own database. The Overview shows the tables and rows. Tight creates `workspace/workspace.db` and Loose keeps `loose/workspace.db`. The database survives Continue. Record the branch and assumptions behind an experiment so another agent can reproduce it. Database entries are research notes and still need verification.

Agents with shell access can use Python and `sqlite3` directly. For providers without a shell, install `ui/requirements.txt` in the pipeline environment. An agent can return one fenced `qed-python` or `qed-sql` block as its entire intermediate answer. QED runs Python in an isolated Monty interpreter with a five-second limit and no project files, network, or third-party packages. SQL accepts one statement against the current project. Board replies have read-only SQL access. Each request adds a model turn, up to three per call. Helper delegation has its own settings.

### Subagents

Every agent can hand independent side tasks to subagents (checking a special case, computing an example, looking for a counterexample). It ends its answer with a `qed-subagents` block; the harness runs the tasks in parallel, records them in `<run>/subagents/`, posts a board event and asks the agent again with the results. The Overview lens lists each subagent with its caller, state, model and result. Configure it in `config.yaml`:

```yaml
subagents:
  enabled: true
  max_per_call: 3   # subagents one answer may start
  max_rounds: 1     # rounds before the agent must answer
  tier: ""          # "" = the caller's model, or a tier name
```

Each subagent is a model call, and the caller is asked a second time, so heavy use increases quota usage.

### Per-Agent Model Selection

Every agent role is configured as a dict with at least a `provider` field. Any other field overrides the corresponding knob from the global `claude:` / `codex:` / `gemini:` section for that one agent. Knobs you don't set fall back to the global section.

```yaml
decomposition:
  models:
    decomposer:
      provider: "codex"
      model: "gpt-6-astra"          # overrides global codex.model
      reasoning_effort: "max"       # overrides global codex.reasoning_effort

    single_prover:
      provider: "claude"
      model: "claude-fable-5-1"     # use global.anthropic.claude-fable-5-1 for Bedrock

    detailed_verifier:
      provider: "gemini"
      model: "gemini-4-carbon"
      thinking_level: "HIGH"

    # Falls back entirely to global codex defaults
    structural_verifier:
      provider: "codex"
```

All three providers accept a `model` override. Use `reasoning_effort` for Codex or Claude and `thinking_level` for Gemini. The legacy `gemini` CLI also accepts `thinking_budget`. For Claude, the **auth mode** (subscription / api_key / bedrock) stays global (controlled by `claude.provider`).

The same dict shape applies to:

- `pipeline.literature_survey` and `pipeline.proof_summary`
- All six `decomposition.models.*` agents (decomposer, single_prover, regulator, structural_verifier, detailed_verifier, verdict)
- All four `standalone_verifier.*` agents (judge, structural_verifier, detailed_verifier, problem_reviewer)

### Key Config Fields

See [`config.yaml`](../config.yaml) for the full reference with comments. The most important fields:

| Field | Description |
|-------|-------------|
| `pipeline.literature_survey` | Per-agent dict for the Stage 0 survey |
| `pipeline.proof_summary` | Per-agent dict for the Stage 2 summary |
| `decomposition.models.*` | Model and effort overrides for individual agents, including research specialists |
| `decomposition.max_proof_attempts` | Proof attempts per revision in Tight without a strategy map |
| `decomposition.max_revisions` | Revisions per attempt in Tight without a strategy map |
| `decomposition.max_decompositions` | Fresh plans in Tight without a strategy map |
| `standalone_verifier.*` | Per-agent dicts for the four standalone-verifier agents |

**Connector** (`decomposition.parallel.lightbulb`, default `true`) compares saved findings with judged gaps in Tight Mode. The switch under **Settings → Research and quota** saves immediately. Updated runners check it on new findings. Turning it off leaves the Orchestrator free to resume paused work before assigning another route and to consider existing routes before REFRAME or EXPAND. A switch can resume a saved checkpoint. HITL asks first.

**Independent lemma verification** (`decomposition.lemma_bank.independent_verify`, default `true`) enables private `@verifier` requests for any agent and recovery of lemmas from rejected work when the bank is enabled. See the [guide](guide.md) for the request format. Reviews spend model quota. Use **Settings → Agent models** to select a model and effort for each specialist. Orchestrator and Strategist have independent model and effort controls in the model pill.

**Cross-pollinate strategies** (`decomposition.parallel.cross_pollinate`, default `false`) enables broader peer exchange after both routes have judged results and gaps. A legacy `cross_pollinate_after` timer alone does not enable it. Changes to broader exchange and independent verification take effect on a new run or Continue.

### Orchestrator reviews and strategy switches

Every mapped Tight project uses Orchestrator reviews in both Auto and HITL. This applies
to older projects on Continue. The Orchestrator reviews strategy judgments and repeated
failed checks. Plan, revision and proof counters record progress. Each configured
weekly quota reserve is enforced independently. Set percentages under
**Settings → Research and quota**. Without a reserve, a model has no weekly brake.

In **Routes**, open the destination route and choose **Select route**, then confirm. The current stage finishes before the branch parks its attempt. Selecting a paused strategy on its original branch resumes the saved files. Selecting a blocked, exhausted or new route authorizes a fresh attempt. Active, refuted and delegated routes are unavailable. A stopped project queues the switch for **Continue**.

For example, while STEP8 owns the only 4CT slot, the parent waits. After an unproved return, use **Select route** in Routes to switch 4CT from ST2 to ST1. To give STEP8 another route, ask `@chair` on the child's Board; the Family Orchestrator decides whether the family keeps spending on it. The child waits for its parent slot before spending quota. The judge can still move on when the route is blocked or refuted. A stopped parent queues a retry until Continue.

**Steering through the Orchestrator.** On the Board, ask `@strategist` directly, for example “Switch b2 to ST3” or “Abandon ST4 on b1 and try ST7”. The Orchestrator can also suggest a change during synthesis or a blocker review if it finds concrete evidence of a dead end. A switch parks the current checkpoint. Abandonment keeps the files but takes the route out of automatic selection. The Orchestrator cannot override a delegated slot, take another branch’s assignment, or grant itself more budget. HITL waits for approval or rejection on the affected branch. Other branches can continue.

**Live counts.** The strategy pill sets concurrent branches (one or more, with no upper limit). Settings also controls the number of panelists (1–5) and the distinct-strategy limit (0 means unlimited). Coverage in Auto still reserves the first try on each route. Increasing a count can increase quota usage.

**Interrupted strategy reviews.** In Tight mode, Continue finishes a pending strategy map, expansion or stagnation review on its original attempt before branches choose routes. QED reuses saved proposals and matching critiques. If the Orchestrator’s validated result is already saved, QED finishes applying it locally. A partial draft never spends a review or triggers map approval.

**Windows checkpoint recovery.** If another program holds `strategies/status.json` open, QED retries the rename. If the file stays busy, QED publishes the complete update to `strategies/status.json.ready` in the same folder. The Harness reads that checkpoint first, including after a restart. The next write or heartbeat moves it back when Windows allows the rename. Keep the whole project folder when copying a run. A `.tmp` file can be incomplete and is never used for recovery.

**Long thoughts.** Codex and Claude Code treat five silent minutes as a lost connection and throw the thought away. QED turns those limits off for its own calls, so `call_timeout_seconds` (8 hours by default, 0 for none) is the only one left. For Claude, a limit already set in your environment still wins. Codex conversations saved before this change start afresh from the saved work.

**Crash recovery.** A branch crash requests Safe Stop so surviving work can checkpoint. A running Harness server watches for crashes and unexpected process exits and stops the attached project tree. Check the Board and Activity before continuing. A process that already exited can only resume from its last saved work.

### Weekly quota brakes

Open **Settings > Research and quota**. Enter the weekly percentage to keep and turn on the switch for each model you want to monitor. To change an enabled brake, edit the number and select **Apply**. Default Settings apply to new projects. A project change takes effect while it runs. The Harness enforces every configured reserve automatically.

At 40% remaining or less, a 40% brake requests Safe Stop Now for every active branch and attached subproject, even if the parent is idle. Unrelated projects continue. Any one enabled model can trigger the stop. When two linked projects set a brake on the same model, the higher reserve wins. The Board records the reason. After a stop, wait for reset or change the brake, then use **Continue**. Report delays and calls finishing safely can take the balance below the threshold.

Keep a Harness server running to monitor usage. The browser can be closed. QED reads weekly quota events from local Codex session logs. Codex models can have different thresholds on the shared account balance. A missing reading cannot trigger a brake. For providers without a weekly meter, a local usage monitor can write `~/.qed/weekly_quota.json` keyed by `provider/model`, with numeric `remaining` (percent) and `reset` (Unix seconds). Expired readings are ignored. QED never converts token counts into subscription percentages.

## Standalone Proof Verifier

A standalone tool for checking mathematical proofs or problem statements. Two modes:

- **Verify a proof** (default): Takes a problem + proof pair, classifies difficulty as Easy or Hard, then routes through a 1-agent (Easy) or 3-agent (Hard) verification pipeline. Hard problems go through structural verification first, then detailed verification only if structural passes.
- **Review a problem** (`--problem-only`): Takes just a problem statement and checks whether it is well-defined — reports on clarity, consistency, completeness, and soundness.

Supports Claude, Codex, and Gemini. Provider settings are in the `standalone_verifier` section of `config.yaml`.

On Windows, run each command below as `.\run_qed.ps1 run_verifier.sh <arguments>`, which runs it through Git Bash with the project's Python. Elsewhere, use your activated environment with `QED_PYTHON` set as described under [macOS and Linux](#macos-and-linux).

### Quick Start

**Verify a proof:**

1. Place your problem statement in `standalone_verifier/problem.txt`.
2. Place the proof in `standalone_verifier/proof.txt`.
3. Run:

```bash
bash run_verifier.sh
```

**Review a problem statement only:**

```bash
bash run_verifier.sh problem.txt --problem-only
```

Reports are written to `standalone_verifier_result/`:

| File | When |
|------|------|
| `report.md` | Always — combined final report |
| `structural_report.md` | Hard problems — structural verifier's raw output |
| `detailed_report.md` | Hard problems, structural PASS — detailed verifier's raw output |

If you reuse an output directory, a skipped stage can leave a report from an earlier run. Use `report.md` for the current result.

### Options

```bash
# Custom input files
bash run_verifier.sh problem.txt proof.txt

# Problem-only review (no proof needed)
bash run_verifier.sh problem.txt --problem-only

# Override provider for all agents
bash run_verifier.sh problem.txt proof.txt --provider gemini

# Override model
bash run_verifier.sh problem.txt proof.txt --provider claude --model claude-fable-5-1
```

## Security Warning

QED enforces CLI restrictions even for saved projects with legacy bypass settings. Use recent CLI versions supporting these flags. There is no unrestricted retry.

- Codex uses workspace-write with no approval escalation or direct shell network access. Hosted search remains available.
- Claude Code uses restricted mode with workspace file tools and optional web search. Shell commands, WebFetch and external MCP servers are unavailable. Tasks requiring scripts need a different provider.
- Antigravity and Gemini CLI request their native sandbox. Install the sandbox prerequisites for your platform.
- Standalone verification calls in `verify/verify.py` use temporary working directories.

These controls vary by provider and do not guarantee read isolation or protect against a malicious CLI executable. Use trusted CLI paths. The separate computational sandbox for QED scripts has its own configuration.

**Recommendations:**
- Review the prompts in `prompts/` before running.
- Run in an isolated environment (container or VM) when possible.
- Avoid running on machines with sensitive credentials or data.
- Monitor the agent logs (`AUTO_RUN_LOG.txt`) during execution.
