/** One name per agent, everywhere the interface shows one (Board, Activity,
 *  mentions, replies). Handles stay the Board's ids; these are what people read.
 *  `@chair`, `@judge` and `@harness` are accepted as mentions too. */
export const ROLE_NAMES: Record<string, string> = {
  orchestrator: 'Harness',
  human: 'You',
  all: 'Everyone',
  literature_survey: 'Literature Survey',
  strategist: 'Chair',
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
  loose_prover: 'Loose Prover',
  loose_verifier: 'Loose Verifier',
  teacher: 'Teacher',
  cartographer: 'Cartographer',
  connector: 'Connector',
  researcher: 'Loose Researcher',
  adversarial: 'Adversarial Reviewer',
  lemma_verifier: 'Lemma Verifier',
  extractor: 'Evidence Extractor',
  seminar: 'SEMINAR',
  conference: 'SEMINAR',
  subagent: 'Subagent',
  architect: 'Architect tier',
  worker: 'Worker tier',
  provers: 'All provers',
  verifiers: 'All verifiers',
};

/** The name for a Board handle; unknown handles read as words ("foo_bar" -> "Foo bar"). */
export function roleName(handle: string | undefined | null): string {
  if (!handle) return '';
  const h = handle.replace(/^@/, '');
  return ROLE_NAMES[h] ?? h.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
}

/** Readable mentions the Board also accepts, folded back to their handles. */
const ALIASES: Record<string, string> = {
  chair: 'strategist', judge: 'strategy_judge', harness: 'orchestrator', qed: 'orchestrator', manager: 'orchestrator',
};

export function handleOf(name: string): string {
  const h = name.replace(/^@/, '').toLowerCase();
  return ALIASES[h] ?? h;
}
