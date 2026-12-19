# QED Harness

**Parallel proof search you can watch and steer.** A fork of
[proofQED/QED](https://github.com/proofQED/QED), the open-source multi-agent
system for proving theorems on open problems, by Chenyang An, Qihao Ye, Minghao
Pan and Jiayun Zhang ([paper](https://arxiv.org/abs/2604.24021)). Upstream
remains the reference for the method and its results.

The fork turns one proof attempt into research you can watch, in three modes.
**Tight** runs a fixed pipeline: a panel of strategists maps the routes to a
proof, branches pursue several at once, a blocking lemma can become a subproject
of its own, and every proof passes a verification cascade. **Loose** gives one
Key Prover a long working session with direct tools and an independent referee.
**Hybrid** runs the project as a research institution: the agents decide what to
investigate, ask and invite each other on the Board, and open investigations,
seminars or child projects. The Harness only verifies results, enforces human
approvals, holds hard spending limits and keeps verifiers independent. Every
step shows up live in a desktop interface, where you approve plans, redirect
work and talk to the agents while the run continues. Context isolation and cheap
pre-checks spend less model time on each step.

<p align="center"><img src="docs/images/harness-overview.png" alt="The QED Harness Overview: a Four Color Theorem project waiting on a running subproject, its pipeline stages, and the proof map with eight strategies around the theorem" width="100%"></p>

QED takes a theorem stated in LaTeX and returns a rigorous natural-language
proof, or a record of how far it got. Agents built on the Claude, Codex and
Gemini CLIs survey the literature, map routes to a proof, plan and write it,
and verify it before anything is accepted.

## What the fork adds

| Area | What the fork adds |
| --- | --- |
| Hybrid Mode | Colleagues working in `qed` command turns; Orchestrator sittings; delivery receipts; watchers that keep the family's knowledge current; one idle wake-up instead of a pause ladder |
| Running | Safe Stop, Safe Stop Now and Immediate Stop; resumable calls on every provider; one-click Windows launchers |
| Proof cycle | Strategy map before planning; split key/detail provers; targeted patches; escalation instead of improvising |
| Loose Mode | One warm frontier session with direct tools, a shared SQLite workspace and an independent referee |
| Verification | Cheap screens that can only reject; full-effort confirmation that alone can accept; Python verdict |
| Strategies | A panel of strategists; a judge that rules on routes; full coverage of the map in Auto; stagnation reviews |
| Scale | Parallel branches; nested subprojects that prove a blocking lemma as a child project |
| Memory | Message board, pull-based lemma bank, provenance ledger, subagents, a shared research database |
| People | Auto or HITL approval, live guidance, the Orchestrator's steering, an attention inbox |
| Interface | React desktop Harness with five views, a live Flow view of the agents, sounds and desktop notifications, two themes |
| Cost | Context isolation, Python pre-checks, a literature digest, slimmer prompts |

[FORK_NOTES](FORK_NOTES.md) explains each change and why it was made. The
architecture is also loosely based on OpenAI's
[prompt for its proof of the Cycle Double Cover Conjecture](https://cdn.openai.com/pdf/04d1d1e4-bc75-476a-97cf-49055cd98d31/cdc_prompt.pdf): diverse
routes explored independently, a registry of approach families, blocked routes
reopened only with a new mechanism, adversarial verification, and a root agent
that keeps synthesising and redirecting. Four Anthropic articles also inspired it, including [Multi-agent governance](https://www.anthropic.com/research/multi-agent-governance),
[*Safely scaling multi-agent teams with Claude Fable 5.2*](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/)
(a lead agent with many helpers sharing one database, and a push not to give up
early) and [*Evidence from scaling agents at Anthropic*](https://www.anthropic.com/institute/scaling-agents)
(larger teams reach results faster), and
[*Unhobbling agent harnesses*](https://claude.dev/blog/unhobbling-agent-harnesses/)
(remove structure the agents no longer need, keep hard limits and checks of
finished work; it guides the [Hybrid redesign](docs/hybrid-institution.md)). The **Flow** view in Activity is based on
[Agent Flow](https://github.com/patoles/agent-flow) by Simon Patole.

## Quick start

You need [Git for Windows](https://git-scm.com/download/win), Python 3.11+ and
at least one model CLI, signed in.

```powershell
git clone https://github.com/brunobrunobrews/QED.git
cd QED
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r ui\requirements.txt
npm install -g @openai/codex   # or Claude Code: irm https://claude.ai/install.ps1 | iex
codex login
```

Then double-click **`start_ui.cmd`**. The Harness opens on
<http://localhost:8501>. Choose **New project**, paste the problem in LaTeX,
choose Tight, Hybrid or Loose, and start. A run keeps going when you close the
browser; **Continue** resumes it from its last checkpoint.

From a terminal, `.\run_qed.ps1` proves `problem\problem.tex`. The commands
above are for Windows; macOS and Linux, API keys, models and limits are covered
in [Setup and configuration](docs/setup.md).

## Documentation

| Page | What it covers |
| --- | --- |
| [Setup and configuration](docs/setup.md) | Installing, the two authentication tracks, models, limits, quota brakes, the standalone verifier, security |
| [Editing agent prompts](prompts/README.md) | Entry points, runtime context, addresses and response formats |
| [Running proofs](docs/guide.md) | How a run proceeds, steering it, subprojects, resuming, logs and output files |
| [Architecture guide](docs/architecture.html) ([Spanish](docs/architecture.es.html)) | The whole system with diagrams |
| [Hybrid institution](docs/hybrid-institution.md) · [Decision records](docs/adr/) | Autonomous starts, shared family capacity, optional human participation and verification |
| [Hybrid architecture and review](docs/hybrid.html) · [Decision map](docs/hybrid-map.svg) | Research decisions, the Knowledge Bank, independent experiments and recovery |
| [FORK_NOTES](FORK_NOTES.md) | What the fork changes and why, section by section |

<p align="center"><img src="docs/proof-cycle.svg" alt="The QED proof cycle: literature survey, strategist, selection, composer, provers, pre-checks, verification cascade, verdict, and the regulator's three retry levels" width="100%"></p>

## Safety

Agents run model CLIs with file access in your project folder. QED restricts
each CLI (sandboxed Codex, restricted Claude Code, sandboxed Gemini), but these
controls do not guarantee isolation. Review the prompts in `prompts/`, prefer a
VM or a machine without sensitive credentials, and read the
[security notes](docs/setup.md#security-warning).

## Research network

[Research Map and existing project migration](docs/research-network.md) ·
[Shared architecture diagram](docs/network-map.svg) ·
[Design notebook](docs/hybrid-institution.md)

## Credits and citation

QED was created by Chenyang An, Qihao Ye, Minghao Pan and Jiayun Zhang. Their
[five expert-verified results](docs/upstream-results.md), in PDE, algebraic
geometry, probability and inverse problems, were produced with upstream QED and
are theirs. This fork is maintained by
[brunobrunobrews](https://github.com/brunobrunobrews) and builds on their work.
Its multi-route architecture also draws loosely on OpenAI's
[Cycle Double Cover prompt](https://cdn.openai.com/pdf/04d1d1e4-bc75-476a-97cf-49055cd98d31/cdc_prompt.pdf)
and was inspired by four Anthropic articles,
[*Multi-agent governance*](https://www.anthropic.com/research/multi-agent-governance),
[*Safely scaling multi-agent teams with Claude Fable 5.2*](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/),
[*Evidence from scaling agents at Anthropic*](https://www.anthropic.com/institute/scaling-agents) and
[*Unhobbling agent harnesses*](https://claude.dev/blog/unhobbling-agent-harnesses/). The Activity
**Flow** view is based on [Agent Flow](https://github.com/patoles/agent-flow) by Simon Patole
(Apache-2.0). See the [credits in FORK_NOTES](FORK_NOTES.md#credits).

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

## License

MIT, as upstream: see [LICENSE](LICENSE), which keeps the original copyright
notice. The fork's changes are released under the same license.

### Research ownership and stop behavior

[Chapter 13](docs/architecture-map.svg#part13) shows how an agent's question becomes a reviewed investigation. The [design](docs/research-design.md#research-ownership) covers durable ownership, authority, the family graph, branch execution and promotion. See [the guide](docs/guide.md#three-ways-to-stop) for Safe Stop Now, the cooperative wrap-up option used by quota brakes.
