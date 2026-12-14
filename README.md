# QED

**Authors:** Chenyang An (<cya.portfolio@gmail.com>) Qihao Ye (<q8ye@ucsd.edu>) Minghao Pan (<mpan2@caltech.edu>) Jiayun Zhang (<landiveo@gmail.com>)

**Paper:** [QED: An Open-Source Multi-Agent System for Generating Mathematical Proofs on Open Problems](https://arxiv.org/abs/2604.24021)

<details>
<summary><b>Citations</b></summary>

For the QED system, cite the workshop paper.

```bibtex
@inproceedings{an2026qed,
    title={{QED}: An Open-Source Multi-Agent System for Generating Mathematical Proofs on Open Problems},
    author={Chenyang An and Qihao Ye and Minghao Pan and Jiayun Zhang},
    booktitle={3rd AI for Math Workshop: Toward Self-Evolving Scientific Agents},
    year={2026},
    url={https://openreview.net/forum?id=EPCNlZRUc3}
}
```

For the wave-equation weight construction and its applications, cite the [Carleman paper](https://arxiv.org/abs/2609.06283).

```bibtex
@article{an2026carleman,
    title={{Carleman} Estimates for Wave Equations on the Half-Line: {AI}-Assisted Weights and Applications},
    author={An, Chenyang and Wang, Yu and Ye, Qihao and Zhang, Zhongqiang and Zhuang, Qiao},
    journal={arXiv preprint arXiv:2609.06283},
    year={2026}
}
```

</details>

QED is a multi-agent pipeline that takes a mathematical problem statement in LaTeX and produces a rigorous natural-language proof. The pipeline orchestrates Codex (and optionally Claude and Gemini) through their respective CLIs via bash subprocesses (minimal extra dependencies required besides the coding CLI themselves). QED conducts the literature survey, decomposes the problem, executes the plan and verifies the proof. So far, QED has produced 5 works in the area of probabilty, PDE, algebraic geometry and inverse problems that are original and nontrivial according to expert evaluations.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=proofQED/QED&type=date&theme=dark&sealed_token=xdfol3Ik3lUq8TNJ73_UIHaIytdiz1R2bitdw_IC6AwHpxre4FD1ddUQd4XHiUB5Z5lbi2g-MEkz20sse5XE0n_31K4sg9RcvTCUU_MrfQ5Zv5JukB28XHTzKs1fUY_mL2j5Xq-Yb6PvMijRFwNIOmtXLenxGBBQh0idHThC3VoWy9BV5smUAyPwc70y" />
  <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=proofQED/QED&type=date&sealed_token=xdfol3Ik3lUq8TNJ73_UIHaIytdiz1R2bitdw_IC6AwHpxre4FD1ddUQd4XHiUB5Z5lbi2g-MEkz20sse5XE0n_31K4sg9RcvTCUU_MrfQ5Zv5JukB28XHTzKs1fUY_mL2j5Xq-Yb6PvMijRFwNIOmtXLenxGBBQh0idHThC3VoWy9BV5smUAyPwc70y" />
  <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=proofQED/QED&type=date&sealed_token=xdfol3Ik3lUq8TNJ73_UIHaIytdiz1R2bitdw_IC6AwHpxre4FD1ddUQd4XHiUB5Z5lbi2g-MEkz20sse5XE0n_31K4sg9RcvTCUU_MrfQ5Zv5JukB28XHTzKs1fUY_mL2j5Xq-Yb6PvMijRFwNIOmtXLenxGBBQh0idHThC3VoWy9BV5smUAyPwc70y" />
</picture>

## Math Research Problems Solved by QED, Verified by Domain Experts

### 1. Lower Bounds for Advection-Diffusion Equations (PDE / Analysis)

**Domain:** Partial differential equations, advection-diffusion, mixing, fluid dynamics.

**What QED solved:** Explicit lower bounds for advection-diffusion equations across three scenarios: a polynomial bound for inviscid shears, a uniform positive lower bound on the mixing scale for diffusive shears, and an exponential bound for rapidly oscillating time-periodic flows. The proofs were generated entirely by QED without expert human intervention.

**Workflow:** Chenyang An ran QED in decomposition mode.The proof was verified by Professor Xiaoqian Xu.

**Paper:** [Lower Bounds for Advection-Diffusion Equations: An Exploration with AI-Generated Proofs (arXiv:2605.20623)](https://arxiv.org/abs/2605.20623)

**Expert:** Xiaoqian Xu, Assistant Professor of Mathematics at Duke Kunshan University and Zu Chongzhi Center for Mathematics and Computational Sciences.

**Problems and proofs:** [`proved_statements/analysis-May-19-2026/`](proved_statements/analysis-May-19-2026/)

<details>
<summary><b>Expert comment (Xiaoqian Xu)</b></summary>

This work is comparable to work published at *SIAM Journal on Mathematical Analysis* (SIMA) or *Journal of Differential Equations* (JDE) or higher.

The paper captures three typical scenarios a human researcher might face:

1. **Section 2 (polynomial bound for inviscid shears):** This shows that AI is good at handling prove-or-disprove problems. If one direction is not that hard, AI may be able to solve it. This is quite different from human researchers.

2. **Section 3 (diffusive shears):** Given results from humans, AI can easily fill in the gaps and optimize the constants. This illustrates universally useful ways of using AI.

3. **Section 4 (oscillating flows):** This is remarkable. The problem itself is intuitive, but solving it would mean spending months learning Floquet theory—painful for someone not versed in functional analysis. AI solved it nicely. The proof is standard, but what's hard is the combination of standard techniques from quite different fields—a common scenario for human researchers, particularly when training students.

**On AI capability:** This shows that the lower bound for AI (since there is almost no cost in human effort, like learning or thinking) is already quite high. It may suggest that mathematics under a certain level—a level that we cannot even call medium for average mathematicians—should be seen as trivial.

See the [full expert comments](proved_statements/analysis-May-19-2026/README.md#expert-comments) for complete details.

</details>

---

### 2. Local Invariant Cycle Theorem over Integers for $H^1$ (Algebraic Geometry)

**Domain:** Algebraic geometry, Hodge theory, monodromy, cohomology of degenerations.

**What QED solved:** The invariant cycle theorem (Clemens-Schmid, 1970s) states that for a semistable family of complex projective varieties, the invariant class on a nearby smooth fiber extends to the total space. This was known over $\mathbb{Q}$ but open over $\mathbb{Z}$. In February 2026, Arapura-Greer-Zhang showed the integral version fails for $H^2$. QED proved that the integral version **holds for $H^1$**: for a one-parameter family $X \to B$ over a disk with simple normal crossing central fiber, the restriction map $H^1(X, \mathbb{Z}) \to H^1(X_t, \mathbb{Z})^T$ to the monodromy-invariant submodule is surjective. **AI's proof (April 25, 2026) was produced before the human proof was released on public (May 15, 2026 in the paper [arXiv:2602.07302](https://arxiv.org/abs/2602.07302)), but is after the time when the human proof was found. AI's work is independent and mathematically different from human experts' proof.** This problem statement is regarded as moderate difficult by the expert.

**Expert:** Yilong Zhang, Limited Term Assistant Professor in the Department of Mathematics at the University of Georgia,one of the authors of [arXiv:2602.07302](https://arxiv.org/abs/2602.07302).

**Workflow:** Chenyang An ran QED in decomposition mode. QED produced the proof through 1 plan, 2 revisions, and 7 attempted proofs in total. The proof was verified by Professor Yilong Zhang.

**Problems and proofs:** [`proved_statements/algebraicgeometry-May-17-2026/`](proved_statements/algebraicgeometry-May-17-2026/)

<details>
<summary><b>Expert comment (Yilong Zhang)</b></summary>

"The method in AI's proof that interprets the coboundary map $H^1(X^*) \to H^2(X, X^*)$ as the residue map is **original**. This actually holds in higher degrees by working with Griffiths' residue, but in degree one, this interpretation is the classical residue and is particularly useful for LICT$_\mathbb{Z}$, since one has the key lemma which is essential in the proof."

"The proof is **elementary and elegant**. (The first lemma is essentially residue theory in complex analysis, and the second is essentially reduced to Picard-Lefschetz theory for curves.) It provides a different point of view on the integral version of the invariant cycle theorem in degree one."

See the [full expert comments](proved_statements/algebraicgeometry-May-17-2026/README.md#expert-comments-from-professor-yilong-zhang) for complete details.

</details>

---

### 3. Return Probability Asymptotics for Lamplighter Walk on $\mathbb{Z}_2 \wr T_d$ (Probability Theory)

**Domain:** Probability theory, random walks on groups, lamplighter random walks, spectral analysis.

**What QED solved:** For $d \ge 3$ and the switch–walk–switch lamplighter random walk on $\mathbb{Z}_2 \wr T_d$ (where $T_d$ is the infinite $d$-regular tree), QED proved the sharp asymptotic
$$p_{2n}(e,e) = \rho_d^{2n} \exp\!\left[-\bigl(\pi^2(\log(d-1))^2 + o(1)\bigr)\frac{n}{\log^2 n}\right], \quad \rho_d = \frac{2\sqrt{d-1}}{d}.$$
The proof cleverly combines probabilistic constructions with spectral analysis.

**Expert:** Minghao Pan, PhD candidate at Caltech Mathematics Department.

**Workflow:** Minghao Pan provided the problem statement to QED with no further mathematical input. QED ran in decomposition mode and produced the correct proof through multiple rounds of refinement, including substantial changes of proof plan by the decomposition agent. The proof was verified by the expert.

**Paper:** [Return Probability for the Switch–Walk–Switch Lamplighter Walk on a Regular Tree (arXiv:2605.21744)](https://arxiv.org/abs/2605.21744)

**Problems and proofs:** [`proved_statements/prob-May-15-2026/`](proved_statements/prob-May-15-2026/)

<details>
<summary><b>Expert comment (Minghao Pan)</b></summary>

This is a research-level open question in probability theory. Without human mathematical input beyond the problem statement, QED generated a correct proof through multiple rounds of refinement, including substantial changes of proof plan by the decomposition agent. The first result is a solid specialized contribution. Its proof has real mathematical content as it cleverly combines probabilistic constructions with spectral analysis. Its significance appears comparable to work suitable for venues such as the *Electronic Journal of Probability* or *Proceedings of the American Mathematical Society*. The question is in the style of precise probabilistic calculations and estimates.

</details>

---

### 4. Total Variation Asymptotics for Switch-Walk-Switch on $\mathbb{Z}_2 \wr \mathbb{Z}$ (Probability Theory)

**Domain:** Probability theory, random walks on groups, lamplighter random walks, total variation distance.

**What QED solved:** Let $P_t^x$ denote the law at time $t$ of the discrete-time switch-walk-switch walk on $\mathbb{Z}_2 \wr \mathbb{Z}$. For $x=(\mathbf{0},0)$ and $y=(\mathbf{0},2)$, QED proved the asymptotic behavior
$$\|P_t^x - P_t^y\|_{\mathrm{TV}} \asymp t^{-1/2},$$
where $\asymp$ denotes equality up to positive multiplicative constants.

**Expert:** Minghao Pan, PhD candidate at Caltech Mathematics Department.

**Workflow:** Minghao Pan provided the problem statement to QED with no further mathematical input. QED ran in decomposition mode and produced the correct proof through multiple rounds of refinement, including substantial changes of proof plan by the decomposition agent. The proof was verified by the expert.

**Problems and proofs:** [`proved_statements/prob-May-15-2026/`](proved_statements/prob-May-15-2026/)

<details>
<summary><b>Expert comment (Minghao Pan)</b></summary>

This is a technically nontrivial PhD-level problem in probability theory. Without human mathematical input beyond the problem statement, QED generated a correct proof through multiple rounds of refinement, including substantial changes of proof plan by the decomposition agent. The question is in the style of precise probabilistic calculations and estimates.

</details>

---

### 5. Carleman Weight Function Construction (Inverse Problems / PDE)

**Domain:** Inverse problems, Carleman estimates, wave equations on half-infinite domains.

**QED contribution:** An early version of QED identified a characteristic-aligned logarithmic weight with sample parameters through seven search rounds under author-derived screening criteria.

**Paper results:** The authors independently derived the admissible parameter ranges and certified the weight. They proved a global half-line Carleman estimate, weighted conditional lateral Cauchy stability, and a finite-depth semilinear reconstruction result with an endpoint graph stabilizer; they also performed the numerical experiments.

**Experts:** Qiao Zhuang (University of Missouri-Kansas City), Qihao Ye (University of California, San Diego), Zhongqiang Zhang (Worcester Polytechnic Institute), and Yu Wang (Southwest Jiaotong University).

**Paper:** Chenyang An, Yu Wang, Qihao Ye, Zhongqiang Zhang, and Qiao Zhuang (2026). [Carleman Estimates for Wave Equations on the Half-Line: AI-Assisted Weights and Applications (arXiv:2609.06283)](https://arxiv.org/abs/2609.06283). See Appendix A for discovery and Appendix B for author-led parameter analysis.

**Search archive and report:** [Code, prompts, and seven-round records](https://github.com/proofQED/QED_wave_Carleman); [Verification Report — Round 7](https://github.com/proofQED/QED_wave_Carleman/blob/893b18ae7f0a701f40883d4df318c1354a70b903/candidates/winning_report.md). The archived AI-generated report checks simplified search conditions; the paper supplies the final mathematical certification. See the [case notes and BibTeX citations](proved_statements/pde-Mar-23-2026/README.md#citations).

<details>
<summary><b>Expert comment (Qiao Zhuang, Qihao Ye, Zhongqiang Zhang, Yu Wang)</b></summary>

The use of LLM-based search aims to replace the traditional hand-crafted process of identifying suitable Carleman weight functions for deriving Carleman estimates. This process is often difficult, highly problem-dependent, and time-consuming, and may still fail to produce a valid construction through manual trial. By automating the search over admissible weight functions under the required structural and inequality constraints, the approach has the potential to systematically explore viable candidates, thereby reducing reliance on ad hoc intuition and extensive analytical effort. This is particularly important for inverse problems, where the construction of an appropriate Carleman weight is a central and highly nontrivial step that directly impacts stability and uniqueness results. An LLM-assisted search framework can help identify feasible weight structures, guide the design of admissible functions, and accelerate the development of Carleman-based methodologies, thereby extending their applicability to more complex or less structured problems. The contribution produced by QED appears comparable in scope and technical depth to specialized analysis papers published in venues such as Journal of Mathematical Analysis and Applications

</details>


## How It Works

QED takes a LaTeX problem statement, orchestrates multiple LLMs to search for a proof, verifies the proof through multi-phase checking, and iterates until the proof passes or retry limits are exhausted. The final output is a rigorous natural-language proof with citations and a summary of the entire proof effort.

The pipeline runs in three stages: literature survey (Stage 0), the decomposition prover (Stage 1), and the proof-effort summary (Stage 2).

The literature survey, decomposer, and prover share the mathematical guidance in [`skill/super_math_skill.md`](skill/super_math_skill.md).

**Easy short-circuit.** During Stage 0, the survey agent classifies the problem as Easy / Medium / Hard. If the classification is **Easy**, the survey agent writes `proof.md` directly and the pipeline exits — Stages 1 and 2 are skipped, so `proof_effort_summary.md`, `summary_log/`, and `decomposition/` are not produced. Medium / Hard problems run all three stages.

## Getting Started

### Prerequisites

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

### Installation

Clone the repository, then choose **either Python `venv` or Conda**:

```bash
git clone https://github.com/proofQED/QED.git && cd QED
```

**Option A: Python `venv`**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r ui/requirements.txt
```

**Option B: Conda**

```bash
conda create -n agent python=3.11 pip -y
conda activate agent
python -m pip install -r ui/requirements.txt
```

For either option, point the launchers at the active environment:

```bash
export QED_PYTHON="$(python -c 'import sys; print(sys.executable)')"
```

In each new terminal or when switching environments, activate your chosen environment (`source .venv/bin/activate` or `conda activate agent`) and repeat the export. This ensures the terminal launchers use the selected environment even when both exist. Without `QED_PYTHON`, `run.sh` and `run_verifier.sh` prefer `.venv/bin/python`, then fall back to the Conda environment `agent`. The UI uses its own Python interpreter unless `QED_PYTHON` overrides it.

Then install the model CLIs you plan to use:

```bash
# Install at least one model CLI; these are separate from Python dependencies.
curl -fsSL https://claude.ai/install.sh | bash  # Claude (macOS/Linux/WSL)
npm install -g @openai/codex               # Codex
curl -fsSL https://antigravity.google/cli/install.sh | bash  # Gemini (macOS/Linux)
```

You can also use an existing Python 3.11+ environment: activate it, install the dependencies, and set `QED_PYTHON` as above.

Before launching QED, complete **[Track 1: API access](#track-1-api-access)** or **[Track 2: Subscription access](#track-2-subscription-access)** below for each model provider you use. Both tracks work with either Python environment and use the same UI, prover, and verifier commands. The default configuration needs only Codex authentication.

### Quick Start (UI Mode — Recommended)

After completing your chosen authentication track, launch QED's Streamlit web UI to edit the problem, configure providers / per-agent models, launch and monitor the pipeline, and stream agent logs from your browser.

```bash
# Launch from your activated venv or Conda environment
python -m streamlit run ui/app.py
```

This opens the app in your browser (default: <http://localhost:8501>). From there:

1. **Edit the problem** — paste your LaTeX problem statement in the **Problem statement (LaTeX)** field.
2. **Pick providers / models** — edit the per-run settings in the sidebar. Edit `config.yaml` to change the defaults.
3. **Run** — hit **Run**. The *Progress* panel shows live indicators for Survey → Decomposition Loop → Summary, with token usage and the latest agent log tail.
4. **Resume** — load the previous output directory and select **Resume From...** to choose a checkpoint.

Keep the page open to retain control of the running process. After a refresh, use **Load** to view progress saved in the output directory.

The UI uses the same `pipeline.py` under the hood.

### Quick Start (Terminal — Alternative)

From your activated venv or Conda environment, with `QED_PYTHON` set as above:

> **First:** write your problem statement in **`problem/problem.tex`** (LaTeX format).

```bash
bash run.sh
```

The input file should be a LaTeX problem statement:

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

When the run finishes, your proof is at `<output>/proof.md`. For Medium / Hard problems a summary of the proof effort is also written to `<output>/proof_effort_summary.md`; Easy problems take the short-circuit path described above and skip the summary stage.

### Runtime Checks

Run this from the repository root with your venv or Conda environment activated:

```bash
# Prompt/config checks plus a short live request for each distinct pipeline configuration
python code/smoke_test.py --config config.yaml
```

The live check requires authenticated model CLIs and consumes model usage. It runs automatically before `run.sh` starts the proof pipeline. Roles with the same settings share one request. During that request, Claude, Codex and Gemini each read a random value from a temporary file and write it to a second file. QED verifies the contents and removes the temporary directory. A missing or incorrect copy stops startup. On Windows, Codex also checks the project directory locally before making a model call.

## Standalone Proof Verifier

A standalone tool for checking mathematical proofs or problem statements. Two modes:

- **Verify a proof** (default): Takes a problem + proof pair, classifies difficulty as Easy or Hard, then routes through a 1-agent (Easy) or 3-agent (Hard) verification pipeline. Hard problems go through structural verification first, then detailed verification only if structural passes.
- **Review a problem** (`--problem-only`): Takes just a problem statement and checks whether it is well-defined — reports on clarity, consistency, completeness, and soundness.

Supports Claude, Codex, and Gemini. Provider settings are in the `standalone_verifier` section of `config.yaml`.

Use your activated venv or Conda environment with `QED_PYTHON` set as described in Installation.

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

## Prover Pipeline

QED runs a structured plan-prove-verify-regulate cycle. A **Decomposer** creates a YAML proof plan (a DAG of intermediate claims), a **Single Prover** executes the plan, two **Verifiers** check the result, and a **Regulator** decides what to do on failure.

**Agents** (each independently configurable to use Claude, Codex, or Gemini):

| Agent | Role |
|-------|------|
| **Decomposer** | Creates a YAML proof plan — a DAG of intermediate claims |
| **Single Prover** | Writes a complete proof following the plan |
| **Structural Verifier** | Checks structure, citations, completeness (phases 1-5) |
| **Detailed Verifier** | Step-by-step mathematical correctness (phase 6) |
| **Regulator** | Analyzes failures and decides the next action |
| **Verdict** | Returns DONE or CONTINUE |

**Three-level retry hierarchy** (controlled by the Regulator):

| Level | When | What happens | Default limit |
|-------|------|--------------|---------------|
| **REVISE_PROOF** | Plan is sound, execution has errors | Re-prove with same plan | 4 per revision |
| **REVISE_PLAN** | Plan has structural gaps | Modify the plan, then re-prove | 4 per attempt |
| **REWRITE** | Fundamental approach is flawed | New decomposition from scratch | 4 total |

When a lower-level limit is exhausted, the system automatically escalates. When all limits are exhausted, the regulator writes a failure analysis for human review.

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

After completing either track, run the [Runtime Checks](#runtime-checks), then use the shared [UI](#quick-start-ui-mode--recommended), [terminal](#quick-start-terminal--alternative), or [standalone verifier](#standalone-proof-verifier) instructions above. The live check consumes usage under the authentication method you selected.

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

See [`config.yaml`](config.yaml) for the full reference with comments. The most important fields:

| Field | Description |
|-------|-------------|
| `pipeline.literature_survey` | Per-agent dict for the Stage 0 survey |
| `pipeline.proof_summary` | Per-agent dict for the Stage 2 summary |
| `decomposition.models.*` | Per-agent dicts for the six decomposition agents |
| `decomposition.max_proof_attempts` | REVISE_PROOF limit (configured: 8) |
| `decomposition.max_revisions` | REVISE_PLAN limit (configured: 4) |
| `decomposition.max_decompositions` | Manual fresh-plan budget (default 3) |
| `decomposition.auto_plan_budget` | **Cover every strategy in Auto**, enabled by default. In Tight Auto, reserve at least 1.5 fresh plans per distinct strategy, rounded up across the whole map. |
| `standalone_verifier.*` | Per-agent dicts for the four standalone-verifier agents |

**Fresh plans in Tight Auto.** In Settings or Limits → Fresh plans, choose **Cover every strategy in Auto**. With the default on, an 11-strategy map gets at least 17 plans. A higher manual setting still wins. All branches share the budget. QED reserves a first attempt for each untried strategy, even if the distinct-strategy cap is lower, and recalculates when the map expands. This can increase model usage. A proof or verified counterexample can end the search early. Unused plans do not force extra attempts. Turn the option off to keep the standard limits. HITL, Loose mode and runs without a strategy map keep their existing limits.

### Live limits and strategy switches

In Tight mode, **Fresh plans**, **Plan edits** and **Proof retries** apply at the next relevant decision. The picker shows your manual value and explains any higher effective budget from Auto coverage or extra grants. Lowering a limit leaves completed work intact. Edits count revision slots including the original plan. Retries count proof slots including the first draft. An older Harness runner may checkpoint and reload once when you first change a limit or strategy.

Open **Steer strategy**, choose the branch and destination, and confirm **Switch at checkpoint**. The current stage finishes before the branch parks its attempt. Selecting a paused strategy on its original branch resumes the saved files. Selecting a blocked, exhausted or new route authorizes a fresh plan, even if the previous budget was spent. Active, refuted and delegated routes are unavailable. A stopped project queues the switch for **Continue**.

For example, while STEP8 owns the only 4CT slot, the parent waits. After an unproved return, use **Steer strategy** on 4CT to switch from ST2 to ST1, or use **Grant child more plans** on STEP8 to retry the same child. Select its strategy and the number of additional plans. The child waits for its parent slot before spending quota. A running child can receive more plans on its active strategy. The judge can still move on when the route is blocked or refuted. A stopped parent queues a retry until Continue.

**Steering through the Chair.** On the Board, ask `@strategist` directly, for example “Switch b2 to ST3” or “Abandon ST4 on b1 and try ST7”. The Chair can also suggest a change during synthesis or a blocker review if it finds concrete evidence of a dead end. A switch parks the current checkpoint. Abandonment keeps the files but takes the route out of automatic selection. The Chair cannot override a delegated slot, take another branch’s assignment, or grant itself more budget. HITL waits for approval or rejection on the affected branch. Other branches can continue.

**Live counts.** The strategy pill sets concurrent branches (one or more, with no upper limit). Settings also controls the number of panelists (1–5) and the distinct-strategy limit (0 means unlimited). Coverage in Auto still reserves the first try on each route. Increasing a count can increase quota usage.

**Interrupted strategy reviews.** In Tight mode, Continue finishes a pending strategy map, expansion or stagnation review on its original attempt before branches choose routes. QED reuses saved proposals and matching critiques. If the Chair’s validated result is already saved, QED finishes applying it locally. A partial draft never spends a review or triggers map approval.

**Windows checkpoint recovery.** If another program holds `strategies/status.json` open, QED retries the rename. If the file stays busy, QED publishes the complete update to `strategies/status.json.ready` in the same folder. The Harness reads that checkpoint first, including after a restart. The next write or heartbeat moves it back when Windows allows the rename. Keep the whole project folder when copying a run. A `.tmp` file can be incomplete and is never used for recovery.

**Crash recovery.** A branch crash requests Safe Stop so surviving work can checkpoint. A running Harness server watches for crashes and unexpected process exits and stops the attached project tree. Check the Board and Activity before continuing. A process that already exited can only resume from its last saved work.

### Weekly quota brakes

Open **Settings > Run limits**. Enter the weekly percentage to keep and turn on the switch for each model you want to monitor. To change an enabled brake, edit the number and select **Apply**. Default Settings apply to new projects. A project change takes effect while it runs. All brakes start off unless configured.

At 40% remaining or less, a 40% brake requests Safe Stop for every active branch and attached subproject, even if the parent is idle. Unrelated projects continue. Any one enabled model can trigger the stop. When two linked projects set a brake on the same model, the higher reserve wins. The Board records the reason. After a stop, wait for reset or change the brake, then use **Continue**. Report delays and calls finishing safely can take the balance below the threshold.

Keep a Harness server running to monitor usage. The browser can be closed. QED reads weekly quota events from local Codex session logs. Codex models can have different thresholds on the shared account balance. A missing reading cannot trigger a brake. For providers without a weekly meter, a local usage monitor can write `~/.qed/weekly_quota.json` keyed by `provider/model`, with numeric `remaining` (percent) and `reset` (Unix seconds). Expired readings are ignored. QED never converts token counts into subscription percentages.

## Pipeline Details

### Stage 0: Literature Survey

A survey agent evaluates the problem's difficulty (Easy / Medium / Hard) and researches the mathematical landscape: classifying the problem domain, identifying applicable theorems, and cataloguing related results. Output is saved to `<output>/related_info/` (`difficulty_evaluation.md` plus, for Medium / Hard, `related_work.md`) for downstream agents.

If the agent classifies the problem as **Easy**, it also writes the final `proof.md` directly and the pipeline returns immediately — Stages 1 and 2 are skipped. For Medium / Hard problems, control passes to Stage 1.

### Stage 1: Decomposition Proof Loop

The decomposition prover runs here. See the "Prover Pipeline" section above for the agent roles and the three-level retry hierarchy.

### Stage 2: Summary

After the proof loop finishes (success or retry limits exhausted), a summary agent reads all generated files and writes `proof_effort_summary.md` — a comprehensive record of the entire proof journey. Stage 2 only runs for Medium / Hard problems; the Easy short-circuit skips it.

### Verification System

Verification is split into two phases, each run by a separate agent:

**Structural verification (phases 1-5):**

1. **Problem-Statement Integrity** — Word-by-word comparison: does the proof actually prove the stated problem?
2. **Citation Verification** — Checks every `<cite>` block; fetches source URLs and verifies that quoted statements match the source.
3. **Subgoal Tree Structure** — Validates the proof's decomposition into subgoals for completeness and well-formedness.
4. **Additional Rules** — Applies any human-provided verification criteria from `human_help/` files.
5. **Decomposition Adherence** — Checks that the proof follows the decomposition plan.

**Detailed verification (phase 6):**

6. **Step-by-step verification** — Fine-grained logical checking with computational verification, subgoal resolution, `<key-original-step>` mismatch analysis, and coverage checks.

### Structured Tags

The proof search agent is required to use two tag formats that the verifier checks:

- **`<cite>...</cite>`** — Every external result (theorem, lemma, etc.) must include: type, title, authors, source URL, exact statement, and usage description. The verifier independently checks each citation's faithfulness.
- **`<key-original-step>...</key-original-step>`** — Every nontrivial, original step must be wrapped in this tag with maximal detail. The verifier flags untagged hard steps and inflated tags.

### How Models are Called

No agent framework is used. All model calls are bash subprocesses:

- **Claude:** `claude -p --output-format json --model <model> <prompt>`
- **Codex:** `codex --search -m <model> exec --json -C <dir> <prompt>`
- **Gemini:** `agy --model <model> --effort <level> --output-format json -p <prompt>`

Each call is wrapped in `asyncio.run_in_executor` so the event loop stays non-blocking. Token usage from each call is parsed from JSON stdout and tracked in `TOKEN_USAGE.md` and `token_usage.json`.

## Human Guidance

You can steer both the prover and the verifier while the pipeline runs. The decomposition prover reads optional per-run guidance files from `human_help/`:

- **`human_help/additional_prove_human_help_global.md`** — Hints for the decomposer / single prover. Editable at any time during a run.
- **`human_help/additional_verify_rule_global.md`** — Verification criteria treated as hard requirements by the structural verifier.

### Delegating a blocked theorem in tight mode

Only the **Top Strategist** (`@strategist`, the Chair) can request a subproject. Panelists, decomposers and provers should record the exact missing statement, failed repairs and counterexamples. The strategy judge must mark the latest attempt **BLOCKED**. An untried, active, refuted or simply exhausted route is ineligible.

**When a child is worth the cost.** The judge must identify a theorem-strength gap at level 5 and explain why one saved step carries almost all the remaining difficulty. Assuming that step, the rest of the route should follow by concrete deductions and routine checks. The Harness checks that the plan connects the step to GOAL. The Chair then independently explains the reduction, the work left and why cheaper repairs failed. These reasons appear in the handoff before approval. If the step is incidental, other major gaps remain or the reduction is unclear, the branch moves on. Its judgment records what could justify a later revisit. A workspace failure, routine calculation or restatement of the main problem is ineligible.

To disable this feature, set `decomposition.subprojects.enabled` to `false` in the project configuration. Loose mode and standalone terminal runs do not initiate automatic reviews.

**Board requests while stopped.** Choose **Ask on Continue** to save a direct request for any agent. Review or cancel it on the Board. QED sends requests in order when you explicitly start or continue that project. Reloading the Harness and automatic quota retries leave the queue alone. A request cannot restart the project, override Give Up or consume model quota while stopped. Use **Override Give Up** yourself to grant more attempts after a failed proof. **Queue for Run** still delivers guidance on the agent’s next normal pipeline turn.

**Revisit a historical blocker.** In Overview or Board, choose **Draft ST1 STEP8 for Chair**, edit the draft and select **Ask & Reply Now** or **Ask on Continue**. You can also address `@strategist` on the Board with, for example,

```text
/subproject ST1 STEP8
Revisit the forced pairing case. Include the 46-vertex counterexample to the
shortest-splice shortcut and isolate the remaining selection lemma.
```

Replace both IDs with those from your project. QED reads the blocked strategy's own last attempt and revision. The same evidence is required for a Board request or a HITL approval. Older judgments without a recorded reduction cannot start a new child. Already running children can still return their results. In Auto an explicit request such as “Return to ST1 and spawn a subproject for STEP8” follows the same checks as the command. The command never restarts the parent or replaces a newer assignment.

**Approval and cost.** Each review uses the Chair model. Each child is a separate run using your quota. HITL always shows the proposed theorem and handoff for **Approve & start** (or **Approve for Continue** while stopped) or **Decline**, even when map or plan approvals are disabled. Switching to Auto leaves pending decisions pending. Auto asks first for repeat work, a concurrent child, a delayed request, a quota warning, an external project, or after three automatic launches. Discussion alone cannot authorize a launch. QED rechecks the saved handoff and current mode on Continue. Time deliberately spent waiting for Continue does not count as a launch delay.

**Concurrent strategies.** A delegated theorem uses its originating branch’s strategy slot, including when you revisit an earlier blocker. With **1 strat**, a child proving ST1 STEP8 and the parent working on ST2 take turns. An active parent call finishes before the child starts. The parent keeps ST2 assigned and waits before its next strategy call until the child returns a result, stops directly, or is released. With more slots, unrelated branches continue. Nested delegations pass the same slot down the tree. An attached child runs one branch. Finish or release a delegation before removing its slot. This limit applies to strategy work. Board replies and final writeups can still use quota independently.

**While the child works** the parent waits without holding a model slot or the strategy selection lock. A paused, stopped or quota-limited child can be resumed from its indented entry in either theme. **Release child** releases the waiting branch and leaves the child independent. Declining, a failed launch, deletion or an unsuccessful proof lets the branch move on without assuming the theorem. Keep a Harness server running to process requests and results. The sidebar indents each generation beneath its parent.

**When a child runs out of strategies**, open the report under the parent’s subproject entry to see partial results and gaps. The parent Chair gets a Board notice. With Auto coverage enabled, a child paused by an older cap can resume from its checkpoint to try the remaining routes without a new grant. Once the child genuinely exhausts its budget in Auto, the branch resumes with the step **unproved**. No refutation is inferred. If either project uses HITL, the branch waits for you to continue or stop the child.

**Waiting and Stopped.** A live parent shows **Waiting** when children occupy every configured strategy slot and no parent proof calls are active. It resumes automatically as slots are released. Stop remains available. A stopped parent still requires Continue. If a subproject is working on an older strategy, **Wait & prioritize ST1** starts the parent and waits on that branch. A verified handoff starts a fresh ST1 attempt to check the proof, preserving the interrupted attempt’s files. Without a valid proof the branch resumes its existing checkpoint.

**When a child finds a refutation.** A child agent can send a `board-post` to `@strategist` with `type: info` and `refs: parent-refutation`. Include a reproducible contradiction or counterexample, the hypothesis checks and the precise dependency on the parent route. The child Chair independently checks it with the configured Chair model. That review uses model quota. A failed example or a hard proof does not justify stopping.

If the Chair confirms the finding, QED requests Safe Stop for that child and its attached descendants and alerts the immediate parent Chair. After the stop, QED rechecks the delegation, retires only the original blocked attempt’s strategy and saves the reasoning in `subprojects/<request>-refutation.md`. Other strategies keep their assignments. A stopped parent stays stopped. A nested finding goes up one level. Each further escalation requires its own evidence and review.

**Handoff and return.** Each child inherits the parent’s full strategist panel, including each seat’s model and effort, the Chair and the approval settings. The panel proposes and critiques ideas in parallel before the Chair synthesizes the map. The child pursues one strategy at a time. Its initial three-strategy cap extends to cover its map when **Cover every strategy in Auto** is on. A size change during a panel takes effect between phases. QED keeps completed proposals and refreshes critiques if the peer group changes. The Chair's statement becomes its problem. Its brief links to `human_help/brief_files/parent-context.md` with the parent theorem, constraints, original plan, judgment and excerpts of prior proof work. The parent stores request records and evidence in `subprojects/`. Only a matching verified child result returns a proof there. The waiting branch retries the same strategy with a fresh attempt and must check the proof and hypotheses. For an older strategy whose branch has moved on, choose **Revisit ST1** after the proof returns to prioritize it for the next free assignment. Existing assignments and overall budget stay intact. The parent still needs its own verification.

### Nested subprojects and stopping a branch

A child can have its own blocked theorem. Its Chair can delegate that theorem to a grandchild under the same rules. The parent branch waits for the child, and the child branch waits for the grandchild. Each proof returns one level at a time. QED checks for repeated ancestor statements and asks for approval beyond three generations of automatic delegation. There is no hard depth limit. HITL applies at every level.

- **Stop a subproject directly** to return the unresolved step to the waiting branch. The dialog names the parent strategy and explains the effect. When the stop takes effect, QED tells the parent Chair on the Board and resumes the same strategy from its saved attempt in a new attempt slot. The branch gets no proof credit. If the parent itself is stopped, the branch resumes when you continue it. If the original branch has moved on, use **Revisit** to prioritize the historical strategy.
- **Stop a parent** to apply your choice to its attached descendants, including grandchildren. Immediate Stop interrupts active calls. Safe Stop allows active calls to checkpoint, and fails before issuing any stops if a live runner cannot accept it. Only the initiating project can abort the group, and only until one member commits. If a parent requests Safe Stop while a child’s stop is pending, the parent takes control. The child’s old Abort button can no longer cancel the stop. A stop inherited from a parent preserves the dependency. Use **Continue** on the parent to resume the attached projects that took part in the same Safe Stop. The button shows the number of children that will resume. Projects stopped separately, completed projects and approval or quota waits keep their own state. Independent children released with **Release child** are outside the cascade.
- **Stop an intermediate project** to do both. Its descendants stop and its own parent receives the unresolved handoff. Siblings keep running.

## Resuming a Run

Wait for an ancestor’s Safe Stop to finish before restarting a child. Stop or release active descendants before deleting a project or rewinding its history. A rewind detaches subprojects associated with discarded checkpoints and preserves their separate folders.

If the pipeline is interrupted (crash, Ctrl-C, machine shutdown), just re-run with the same output directory:

```bash
# Same command — the pipeline detects prior progress automatically
bash run.sh /path/to/problem.tex /path/to/output
```

The pipeline will:

- Skip the literature survey if already complete.
- Hand off to the decomposition prover, which scans its own `decomposition/` directory hierarchy (attempt → revision → proof) and restores the full state — counters, decomposition plan, attempt history — then continues from the exact interruption point.

## Monitoring a Run

Each pipeline stage writes logs to its own directory under `<output>/`:

| Log file | Location | What it records |
|----------|----------|-----------------|
| `AUTO_RUN_STATUS.md` | `literature_survey_log/`, `summary_log/` | Current pipeline state — step, timestamps, PID. Overwritten on each update. |
| `AUTO_RUN_STATUS.md.history` | Same directories | Append-only event history with timestamps. |
| `AUTO_RUN_LOG.txt` | Same directories | Full streaming output from all agent calls — tool invocations, model responses, token stats. |
| `TOKEN_USAGE.md` | `<output>/` root | Running total of tokens used, broken down per call and per provider. Updated after every agent call. |
| `status.json` | `decomposition/` | Current decomposition state — attempt, revision, proof number, current activity. Updated under a lock. |
| `STATUS.md` | `decomposition/` | The same state rendered for reading. |
| `log.txt` | `decomposition/` | Timeline of all decomposition agent calls. |

## Output Structure

For Medium / Hard problems the full layout below is produced. **Easy** problems only produce `problem.tex`, `proof.md`, `TOKEN_USAGE.md`, `token_usage.json`, `related_info/difficulty_evaluation.md`, and the `literature_survey_log/` directory — Stages 1 and 2 don't run, so `proof_effort_summary.md`, `summary_log/`, and `decomposition/` are absent.

```
<output>/
├── problem.tex                           # Copy of input problem
├── proof.md                              # Final proof
├── proof_effort_summary.md               # Stage 2 summary (Medium / Hard only)
├── TOKEN_USAGE.md                        # Human-readable token tracking
├── token_usage.json                      # Machine-readable token tracking
├── related_info/                         # Stage 0 output
│   ├── difficulty_evaluation.md          #   Easy / Medium / Hard
│   └── related_work.md                   #   Applicable theorems (Medium / Hard only)
├── summary_log/                          # Stage 2 logs (Medium / Hard only)
└── decomposition/                        # Stage 1 artifacts (Medium / Hard only)
    ├── status.json                       # Current state (attempt, revision, proof, activity)
    ├── STATUS.md                         # The same state, rendered for reading
    ├── log.txt                           # Timeline of all agent calls
    ├── failure_analysis.md               # Written when all retry limits exhausted
    └── attempt_N/
        └── revision_N/
            ├── decomposition.yaml        # The proof plan (DAG of intermediate claims)
            ├── decomposer_response.md    # Raw decomposer output
            └── proof_N/
                ├── proof.md              # Complete proof
                ├── prover_response.md    # Raw prover output
                ├── scratchpad.md         # Prover's scratch work
                ├── structural_verification.md # Phases 1-5 report
                ├── detailed_verification.md   # Phase 6 report
                └── regulator_decision.md      # REVISE_PROOF / REVISE_PLAN / REWRITE
```

The hierarchy reflects the three retry levels: `attempt_N` (REWRITE) → `revision_N` (REVISE_PLAN) → `proof_N` (REVISE_PROOF).

## File Structure

```
QED/
├── config.yaml                        # Pipeline configuration
├── run.sh                             # Entry point (smoke test + pipeline)
├── clean.sh                           # Cleanup script
│
├── code/
│   ├── pipeline.py                    # Main orchestrator
│   ├── model_runner.py                # Async wrappers for Claude, Codex, Gemini CLIs
│   ├── decomposition_prover.py        # Decomposition-based prover
│   └── smoke_test.py                  # Pre-flight validation
│
├── prompts/                           # Prompt templates ({placeholder} filled at runtime)
│   ├── literature_survey.md
│   ├── proof_effort_summary.md
│   └── decomposition-prover/
│       ├── decomposition.md
│       ├── single_prover.md
│       ├── proof_verify_structural.md  # Phases 1-5
│       ├── proof_verify_detailed.md    # Phase 6
│       ├── regulator.md
│       └── verdict_proof.md
│
├── problem/
│   └── problem.tex                    # Your problem goes here
│
├── human_help/
│   ├── additional_prove_human_help_global.md
│   └── additional_verify_rule_global.md
│
├── skill/
│   └── super_math_skill.md            # Shared survey, decomposition, and proof guidance
│
└── ui/                                # Streamlit web UI (experimental)
    ├── archived/                      # Historical UI for the previous pipeline
    ├── app.py
    ├── config_panel.py
    ├── process_manager.py
    ├── progress_monitor.py
    └── utils.py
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

## Architecture

<p align="center"><img src="docs/proof-cycle.svg" alt="The QED proof cycle: literature survey, strategist, selection, composer, provers, pre-checks, verification cascade, verdict, and the regulator's three retry levels" width="100%"></p>

See the architecture guide in [English](docs/architecture.html) or [Spanish](docs/architecture.es.html).
The [subproject diagram and stop rules](docs/architecture.html#subprojects) explain which branches wait,
how proofs return and who can cancel a Safe Stop.
