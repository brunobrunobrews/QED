/** One name per agent, everywhere the interface shows one (Board, Activity,
 *  mentions, replies). Handles stay the Board's ids; these are what people read.
 *  `@chair`, `@judge` and `@harness` are accepted as mentions too. */
export const ROLE_NAMES: Record<string, string> = {
  orchestrator: 'Harness',
  human: 'You',
  all: 'Everyone',
  literature_survey: 'Literature Survey',
  strategist: 'Orchestrator',
  strategist_1: 'Strategist 1',
  strategist_2: 'Strategist 2',
  strategist_3: 'Strategist 3',
  strategist_4: 'Strategist 4',
  strategist_5: 'Strategist 5',
  strategists: 'Strategist panel',
  strategy_judge: 'Strategy Judge',
  decomposer: 'Decomposer',
  key_prover: 'Key Prover',
  detail_prover: 'Detail Prover',
  single_prover: 'Single Prover',
  regulator: 'Regulator',
  structural_verifier: 'Structural Verifier',
  detailed_verifier: 'Detailed Verifier',
  escalated_verifier: 'Escalation Verifier',
  proof_writeup: 'Proof Writeup',
  proof_summary: 'Proof Summary',
  loose_prover: 'Key Prover',
  loose_verifier: 'Loose Verifier',
  synthesizer: 'Field Synthesizer',
  immune: 'Immune System',
  teacher: 'Teacher',
  methodologist: 'Methodologist',
  cartographer: 'Cartographer',
  connector: 'Connector',
  researcher: 'Explorer',
  adversarial: 'Immune System',
  lemma_verifier: 'Lemma Verifier',
  messenger: 'Messenger',
  network: 'Messenger',
  extractor: 'Evidence Extractor',
  seminar: 'SEMINAR',
  conference: 'SEMINAR',
  subagent: 'Subagent',
  architect: 'Architect category',
  worker: 'Worker category',
  provers: 'All provers',
  verifiers: 'All verifiers',
};

/** Hybrid names each agent after its organ. Keep in step with HYBRID_NAME in ui/agents_panel.py. */
const HYBRID_NAMES: Record<string, string> = {
  strategist: 'Attention Allocator',
  strategists: 'Opening readers',
  strategist_1: 'Opening Reader 1',
  strategist_2: 'Opening Reader 2',
  strategist_3: 'Opening Reader 3',
  strategist_4: 'Opening Reader 4',
  strategist_5: 'Opening Reader 5',
  researcher: 'Explorer',
  teacher: 'Field Synthesizer',
  cartographer: 'Field Synthesizer',
  connector: 'Field Synthesizer',
  extractor: 'Field Synthesizer',
  structural_verifier: 'Blind Referee · Structure',
  detailed_verifier: 'Blind Referee · Detail',
  escalated_verifier: 'Blind Referee · Escalation',
  lemma_verifier: 'Blind Referee · Lemmas',
  verifiers: 'All Blind Referees',
};

let hybrid = false;
/** The open project's mode decides which names are shown. Set before its views render. */
export function setNameMode(mode?: string) { hybrid = mode === 'hybrid'; }
/** The agent that leads the open project: Attention Allocator in Hybrid, Orchestrator in Tight. */
export const lead = () => roleName('strategist');

/** Stored Board ids predate the separation of the Orchestrator and the Harness. */
export function publicHandle(id: string): string {
  return (id || '').replace(/^@?(strategist|chair|orchestrator)(?=@|$)/, (_, name) =>
    name === 'orchestrator' ? 'harness' : hybrid ? 'allocator' : 'orchestrator');
}

/** The name for a Board handle; unknown handles read as words ("foo_bar" -> "Foo bar"). */
export function roleName(handle: string | undefined | null, strategy?: string): string {
  if (!handle) return '';
  const h = handle.replace(/^@/, '');
  const proof = h.match(/^(.+)_a(\d+)_r(\d+)_p(\d+)$/);
  if (proof) return [roleName(proof[1]), strategy, 'attempt ' + proof[2], 'revision ' + proof[3], 'proof ' + proof[4]].filter(Boolean).join(' · ');
  const job = h.match(/^(.+)_j(\d+)(?:_b(\d+))?$/);
  if (job) return roleName(job[1]) + (hybrid ? ' · #' : ' · Orchestrator action ') + job[2] + (job[3] ? ' · branch ' + job[3] : '');
  return (hybrid ? HYBRID_NAMES[h] : undefined) ?? ROLE_NAMES[h] ?? h.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
}

/** Readable mentions the Board also accepts, folded back to their handles. */
const ALIASES: Record<string, string> = {
  orchestrator: 'strategist', chair: 'strategist', allocator: 'strategist', attention_allocator: 'strategist', explorer: 'researcher',
  field_synthesizer: 'synthesizer', immune_system: 'immune', judge: 'strategy_judge', harness: 'orchestrator', qed: 'orchestrator', manager: 'orchestrator',
};

export function handleOf(name: string): string {
  const h = name.replace(/^@/, '').toLowerCase();
  return ALIASES[h] ?? h;
}
