import { useEffect, useState } from 'react';
import { Accordion } from '../components/Accordion';
import { MathText } from '../components/MathText';
import { Switch } from '../components/Switch';
import { CopyPill } from '../components/CopyPill';
import { useSlidingPill } from '../useSlidingPill';
import { api } from '../api';
import { useSkin } from '../skin';

interface ProofViewProps {
  projectId: string;
  proof: any;
}

function stepTone(s: string) {
  if (s === 'verified') return 'ok';
  if (s === 'failing') return 'bad';
  if (s === 'gap') return 'warn';
  return '';
}

export function ProofView({ projectId, proof }: ProofViewProps) {
  const skin = useSkin();
  const [mode, setMode] = useState<'steps' | 'final' | 'raw'>(() =>
    proof?.proof_succeeded && (proof?.polished_proof || proof?.final_proof) ? 'final' : 'steps',
  );
  const [selectedKey, setSelectedKey] = useState('');
  const [diffOn, setDiffOn] = useState(false);
  const [showUnchanged, setShowUnchanged] = useState(false);
  const [diffSections, setDiffSections] = useState<any[] | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [rawOpen, setRawOpen] = useState('');
  const [rawContent, setRawContent] = useState('');

  const modeRef = useSlidingPill(mode);

  const proofs: any[] = proof?.proofs ?? [];
  const activeProof = proofs.find((p) => p.key === selectedKey) ?? proofs[proofs.length - 1] ?? null;

  useEffect(() => {
    setSelectedKey('');
    setDiffOn(false);
    setRawOpen('');
    setMode(proof?.proof_succeeded && proof?.final_proof ? 'final' : 'steps');
  }, [projectId, proof?.proof_succeeded, !!proof?.final_proof]);

  useEffect(() => {
    if (!diffOn || !activeProof?.prev_key) {
      setDiffSections(null);
      return;
    }
    let cancelled = false;
    setDiffLoading(true);
    api
      .getDiff(projectId, activeProof.prev_key, activeProof.key)
      .then((res) => !cancelled && setDiffSections(res.sections))
      .catch(() => !cancelled && setDiffSections([]))
      .finally(() => !cancelled && setDiffLoading(false));
    return () => {
      cancelled = true;
    };
  }, [diffOn, projectId, activeProof?.prev_key, activeProof?.key]);

  const openRaw = async (rel: string) => {
    if (rawOpen === rel) {
      setRawOpen('');
      return;
    }
    setRawOpen(rel);
    setRawContent('Loading…');
    try {
      const res = await api.getFile(projectId, rel);
      setRawContent(res.content);
    } catch {
      setRawContent('(could not load file)');
    }
  };

  const changedSections = diffSections ? diffSections.filter((s) => s.status !== 'unchanged') : [];

  return (
    <div className="proof-page">
      {proof?.interim_reports?.map((report: { name: string; text: string }) => (
        <Accordion key={report.name} title={'Interim research report · ' + report.name.slice(0, 19).replace('_', ' ').replace(/-(?=\d\d(?:-\d\d)?$)/g, ':')}>
          <MathText text={report.text} block className={skin.mathClass} />
        </Accordion>
      ))}
      {!proofs.length && !proof?.final_proof ? (
        <div className="empty card">
          <h3>No proof written yet</h3>
          <p>
            Once the decomposer and provers produce steps, each lemma and its verification status will appear here as scannable
            cards.
          </p>
        </div>
      ) : (
        <>
          <div className="proof-top">
            {proof?.final_proof || proof?.polished_proof ? (
              <div className="seg-track" ref={modeRef}>
                <button type="button" className={mode === 'final' ? 'on' : undefined} onClick={() => setMode('final')}>
                  {proof?.polished_proof ? 'Polished Proof' : 'Verified Final Proof'}
                </button>
                {proof?.raw_verified_proof ? (
                  <button type="button" className={mode === 'raw' ? 'on' : undefined} onClick={() => setMode('raw')}>
                    Verified Raw
                  </button>
                ) : null}
                {proofs.length ? (
                  <button type="button" className={mode === 'steps' ? 'on' : undefined} onClick={() => setMode('steps')}>
                    Step-by-Step ({proofs.length})
                  </button>
                ) : null}
              </div>
            ) : null}

            {mode === 'steps' && proofs.length ? (
              <div className="stepper">
                {proofs.map((p) => (
                  <button
                    key={p.key}
                    type="button"
                    className={`step-pill${activeProof?.key === p.key ? ' on' : ''}${p.accepted ? ' ok' : !p.accepted && p.failing_steps > 0 ? ' bad' : ''}`}
                    onClick={() => {
                      setSelectedKey(p.key);
                      setDiffOn(false);
                    }}
                  >
                    <span>{p.tag}</span>
                    {p.accepted ? <span className="mark">✓</span> : p.failing_steps > 0 ? <span className="mark">✕</span> : null}
                  </button>
                ))}
              </div>
            ) : null}
          </div>

          {mode === 'final' && (proof?.polished_proof || proof?.final_proof) ? (
            <>
              <div className="final-card card">
                <div className="fc-head">
                  <span className="badge ok">
                    <i />
                    {proof?.polished_proof ? 'Polished & Verified Proof' : 'Verified Proof'}
                  </span>
                  <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                    {proof?.proof_tex ? (
                      <div style={{ width: '11rem' }}>
                        <CopyPill doneLabel={skin.copy.copied} value="Copy .tex" copyText={proof.proof_tex} />
                      </div>
                    ) : null}
                    <div style={{ width: '13rem' }}>
                      <CopyPill doneLabel={skin.copy.copied} value="Copy proof" copyText={proof.polished_proof || proof.final_proof} />
                    </div>
                  </div>
                </div>
                <MathText text={proof.polished_proof || proof.final_proof} block className={skin.mathClass} />
              </div>
              {proof.effort_summary ? (
                <Accordion title="Proof effort summary">
                  <MathText text={proof.effort_summary} block className={skin.mathClass} />
                </Accordion>
              ) : null}
            </>
          ) : mode === 'raw' && proof?.raw_verified_proof ? (
            <div className="final-card card">
              <div className="fc-head">
                <span className="badge accent">
                  <i />
                  Original Verified Raw Proof (pre-simplification)
                </span>
                <div style={{ width: '13rem' }}>
                  <CopyPill doneLabel={skin.copy.copied} value="Copy raw proof" copyText={proof.raw_verified_proof} />
                </div>
              </div>
              <MathText text={proof.raw_verified_proof} block className={skin.mathClass} />
            </div>
          ) : activeProof ? (
            <>
              <div className="meta-bar card">
                <div className="checks">
                  {activeProof.checks.every((c: any) => c.done) ? (
                    <span className="all-done">✓ All checks complete</span>
                  ) : (
                    activeProof.checks.map((c: any) => (
                      <span key={c.label} className={`chk${c.done ? ' on' : ''}`}>
                        <span className="cbox">{c.done ? '✓' : ''}</span>
                        {c.label}
                      </span>
                    ))
                  )}
                  {activeProof.strategy_id ? <span className="badge accent">{activeProof.strategy_id}</span> : null}
                </div>

                {activeProof.prev_key ? (
                  <label className="diff-ctl">
                    <span>Diff vs. {activeProof.prev_tag}</span>
                    <Switch checked={diffOn} label="Diff against previous proof" onChange={setDiffOn} />
                  </label>
                ) : null}
              </div>

              {diffOn ? (
                diffLoading ? (
                  <div className="card" style={{ padding: '1.2rem', display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
                    <span className="spin" />
                    <span>Computing section diff…</span>
                  </div>
                ) : diffSections ? (
                  <>
                    <div className="diff-bar">
                      <span className="badge ok">+{changedSections.reduce((a, b) => a + b.added, 0)}</span>
                      <span className="badge bad">−{changedSections.reduce((a, b) => a + b.removed, 0)}</span>
                      <span className="badge">
                        {changedSections.length}/{diffSections.length} sections changed
                      </span>
                      <label className="diff-ctl" style={{ marginLeft: 'auto' }}>
                        <span>Show unchanged</span>
                        <Switch checked={showUnchanged} label="Show unchanged sections" onChange={setShowUnchanged} />
                      </label>
                    </div>
                    {diffSections.map((sec, idx) =>
                      sec.status !== 'unchanged' || showUnchanged ? (
                        <div key={idx} className="dsec card">
                          <div className="dhead">
                            <strong>{sec.title}</strong>
                            <span
                              className={`badge ${
                                sec.status === 'added'
                                  ? 'ok'
                                  : sec.status === 'removed'
                                    ? 'bad'
                                    : sec.status === 'changed'
                                      ? 'accent'
                                      : ''
                              }`}
                            >
                              <i />
                              {sec.status}
                            </span>
                          </div>
                          {sec.finding && (sec.finding.verdict !== 'PASS' || sec.finding.kind) ? (
                            <div className="dnote warn">
                              <strong>Previous verifier ({sec.finding.kind || sec.finding.verdict}):</strong> {sec.finding.issues}
                            </div>
                          ) : null}
                          {sec.response ? (
                            <div className={`dnote ${sec.response.status === 'FIXED' ? 'ok' : 'warn'}`}>
                              <strong>Prover {sec.response.status}:</strong> {sec.response.note}
                            </div>
                          ) : null}
                          {sec.lines?.length ? (
                            <div className="dcode selectable">
                              {sec.lines.map((ln: string, li: number) => (
                                <div
                                  key={li}
                                  className={`dl ${
                                    ln.startsWith('@@') ? 'hunk' : ln.startsWith('+') ? 'add' : ln.startsWith('-') ? 'del' : 'ctx'
                                  }`}
                                >
                                  {ln || ' '}
                                </div>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      ) : null,
                    )}
                  </>
                ) : null
              ) : (
                <div className="step-cards">
                  {activeProof.steps.map((st: any, i: number) => (
                    <div key={st.step_id || i} className={`scard card ${st.status}`}>
                      <div className="sc-top">
                        <span className="sc-title">
                          <MathText text={st.title} />
                        </span>
                        {st.is_key ? <span className="badge accent">Key step</span> : null}
                        <span key={st.status} className={`badge ${stepTone(st.status)}`}>
                          <i />
                          {st.verifier_kind || st.status}
                        </span>
                      </div>
                      {st.deps?.length ? (
                        <div className="deps">
                          Uses:{' '}
                          {st.deps.map((dep: string) => (
                            <span key={dep} className="dep">
                              {dep}
                            </span>
                          ))}
                        </div>
                      ) : null}
                      {st.claim ? (
                        <div className="sc-claim">
                          <MathText text={st.claim} />
                        </div>
                      ) : null}
                      {st.verifier_issues && st.status !== 'verified' ? (
                        <div className="sc-issue">
                          <strong>Verifier:</strong> <MathText text={st.verifier_issues} />
                        </div>
                      ) : null}
                      {st.prover_response ? (
                        <div className={`sc-resp ${st.prover_response.status === 'FIXED' ? 'ok' : 'warn'}`}>
                          <strong>{st.prover_response.status}:</strong> {st.prover_response.note}
                        </div>
                      ) : null}
                      <Accordion title="Read full step proof" defaultOpen={st.status === 'failing'}>
                        <MathText text={st.body} block className={skin.mathClass} />
                      </Accordion>
                    </div>
                  ))}
                </div>
              )}
            </>
          ) : null}

          {proof?.failure_analysis ? (
            <Accordion title="Failure analysis">
              <MathText text={proof.failure_analysis} block className={skin.mathClass} />
            </Accordion>
          ) : null}

          <Accordion
            title="Raw artifacts & logs"
            badge={`${(activeProof?.raw_files?.length || 0) + (proof?.raw_files?.length || 0)} files`}
          >
            <div className="raw-chips">
              {[...(activeProof?.raw_files ?? []), ...(proof?.raw_files ?? [])].map((f: any) => (
                <button
                  key={f.rel}
                  type="button"
                  className={`btn-pill${rawOpen === f.rel ? ' accent' : ''}`}
                  onClick={() => openRaw(f.rel)}
                >
                  {f.label}
                </button>
              ))}
            </div>
            {rawOpen ? <pre className="raw-pre selectable">{rawContent}</pre> : null}
          </Accordion>
        </>
      )}
    </div>
  );
}
