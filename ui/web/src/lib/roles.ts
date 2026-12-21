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
  teacher: 'Teacher (Legacy)',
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

/** Stored Board ids predate the separation of the Orchestrator and the Harness. */
export function publicHandle(id: string): string {
  return (id || '').replace(/^@?(strategist|chair|orchestrator)(?=@|$)/, (_, name) =>
    name === 'orchestrator' ? 'harness' : 'orchestrator');
}

/** The name for a Board handle; unknown handles read as words ("foo_bar" -> "Foo bar"). */
export function roleName(handle: string | undefined | null, strategy?: string): string {
  if (!handle) return '';
  const h = handle.replace(/^@/, '');
  const proof = h.match(/^(.+)_a(\d+)_r(\d+)_p(\d+)$/);
  if (proof) return [roleName(proof[1]), strategy, 'attempt ' + proof[2], 'revision ' + proof[3], 'proof ' + proof[4]].filter(Boolean).join(' · ');
  const job = h.match(/^(.+)_j(\d+)(?:_b(\d+))?$/);
  if (job) return roleName(job[1]) + ' · Orchestrator action ' + job[2] + (job[3] ? ' · branch ' + job[3] : '');
  return ROLE_NAMES[h] ?? h.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
}

/** Readable mentions the Board also accepts, folded back to their handles. */
const ALIASES: Record<string, string> = {
  orchestrator: 'strategist', chair: 'strategist', judge: 'strategy_judge', harness: 'orchestrator', qed: 'orchestrator', manager: 'orchestrator',
};

export function handleOf(name: string): string {
  const h = name.replace(/^@/, '').toLowerCase();
  return ALIASES[h] ?? h;
}
