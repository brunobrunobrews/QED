import { useState } from 'react';
import { toast } from 'sonner';
import './institution.css';
import { roleName, lead } from '../roles';
import { MathText } from './MathText';


export async function institutionalAction(id: string, action: string, fields: object) {
  const res = await fetch('/api/project/institution', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...fields, id, action }),
  });
  const result = await res.json();
  if (!res.ok) throw new Error(result.error || 'The project changed. Refresh and try again.');
  return result;
}

type Gate = { id: string; revision: number; data: Record<string, unknown>; actor: string; kind: string; line: string };
const token = (g: Gate) => g.id + '/' + g.revision;
export function ResearchInbox({ project, refresh, section }: { project: any; refresh: () => void; section: string }) {
  const state = project.controls.institution;
  const [checked, check] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState('');
  if (!state) return null;
  const human = state.human;
  const gates: Gate[] = section === "Inbox" ? state.approvals : [];
  const selected = gates.filter(g => checked.includes(token(g)));
  const send = async (action: string, fields: object) => {
    setBusy(true);
    try {
      await institutionalAction(project.meta.id, action, fields);
      check([]); setEdit(''); refresh();
      if (action === 'note') toast.success('Saved to your notes');
      if (action === 'direct' || action === 'contribute') toast.success('Reply posted to the Board');
      if (action === 'generalize') toast.success('Created a new project with the prior proof in its Brief.');
    } catch (e: any) { toast.error(e.message); } finally { setBusy(false); }
  };
  const decide = (items: Gate[], action: string, text?: string) => send('decide', {
    choices: items.map(({id, revision}) => ({id, revision, action, text})),
  });
  return <div className="rs-inbox">
    <fieldset disabled={busy}>
      {section === 'Inbox' && !gates.length && !state.decisions?.length && !(human.joined && state.invitations?.length) &&
        <div className="rs-empty"><strong>Nothing needs your attention</strong>
          <p>{state.hitl ? 'Decisions, approval requests and research invitations appear here.' : 'Auto schedules eligible work. Questions for the director still appear here.'}</p></div>}
      {section === 'Inbox' && state.decisions?.map((m:any) => <section key={m.id}>
        <div className="rs-kicker">Director decision · M{m.id}</div>
        <MathText text={m.text} block />
        <form onSubmit={e => {e.preventDefault(); send('direct',{text:new FormData(e.currentTarget).get('decision'),reply_to:m.id,to:['@orchestrator']});}}>
          <textarea name="decision" required aria-label="Director decision" placeholder={`Give direction to the ${lead()}…`} />
          <button className="primary">Send decision</button>
        </form>
      </section>)}
      {section === 'Memory' && state.closure === 'complete' && <form onSubmit={e => {
        e.preventDefault(); send('generalize',{text:new FormData(e.currentTarget).get('goal')});
      }}>
        <label>Generalize the theorem<textarea name="goal" placeholder="State the new theorem with its hypotheses" required /></label>
        <button>Create separate project with prior proof</button>
      </form>}
      {gates.length > 0 && <section>
        <div className="institution-row"><strong>Approval inbox</strong>
          <button type="button" disabled={!selected.length || selected.some(g=>token(g)===edit)} onClick={() => decide(selected, 'approve')}>Approve selected ({selected.length})</button>
        </div>
        {gates.map(g => <article key={token(g)}>
          <div className="institution-row">
            <label><input type="checkbox" checked={checked.includes(token(g))}
              onChange={e => check(e.target.checked ? [...checked,token(g)] : checked.filter(x => x !== token(g)))} />
              <strong>{g.kind === 'project' ? 'Subproject' : g.kind[0].toUpperCase()+g.kind.slice(1)}</strong> · {roleName(g.actor).replace(' · Orchestrator action ', ' · #')}</label>
            <small title={g.line}>Revision {g.revision}</small>
          </div>
          <dl className="rs-proposal">
            {Object.entries(g.data).filter(([k,v])=>k!=='args' && k!=='body' && !!v).map(([key,value])=>
              <div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>
                {typeof value === 'object' ? <details><summary>Show details</summary><pre>{JSON.stringify(value,null,2)}</pre></details>
                  : <MathText block text={String(value)}/>}
              </dd></div>)}
            {!!g.data.body && !g.data.question && !g.data.agenda && !g.data.proof && !g.data.statement &&
              <div><dt>Request</dt><dd><MathText block text={String(g.data.body)}/></dd></div>}
          </dl>
          <div className="institution-row">
            {['approve','reject','withdraw'].map(a => <button type="button" key={a} className={a==='approve'?'primary':''}
              disabled={a==='approve' && edit===token(g)} onClick={() => decide([g], a)}>{a[0].toUpperCase()+a.slice(1)}</button>)}
            <button type="button" onClick={() => setEdit(edit===token(g)?'':token(g))}>Revise</button>
          </div>
          {edit===token(g) && <form onSubmit={e => {e.preventDefault(); decide([g],'edit',String(new FormData(e.currentTarget).get('text')));}}>
            <textarea aria-label="Revised action" name="text" required defaultValue={String(g.data.proof||g.data.agenda||g.data.statement||g.data.question||g.data.body||'')} />
            <button>Save for review</button>
          </form>}
        </article>)}
      </section>}
      {state.hitl && section === 'People' && <section>
        <p className="muted">Directors steer research and decide approvals. Join to receive invitations and contribute alongside the team. You keep all director controls.</p>
        <div className="institution-row"><strong>Participation</strong>
          <button type="button" onClick={() => send('participate',{ ...human, joined: !human.joined, available: !human.joined })}>
            {human.joined ? 'Return to Director' : 'Join as researcher'}</button>
          {human.joined && <button type="button" onClick={() => send('participate',{...human, available: !human.available})}>{human.available ? 'Set away' : 'Available'}</button>}
        </div>
        {human.joined && <>
          <form className="institution-row" key={human.topic+human.interests} onSubmit={e => {
            e.preventDefault(); const data = new FormData(e.currentTarget);
            send('participate',{...human,topic:data.get('topic'),interests:data.get('interests')});
          }}>
            <input name="topic" aria-label="Current work" placeholder="I’m working on…" defaultValue={human.topic} />
            <input name="interests" aria-label="Interests" placeholder="Interests and expertise" defaultValue={human.interests} />
            <button>Announce on Board</button>
          </form>
          </>}
      </section>}
      {section === 'Inbox' && human.joined && state.invitations?.map((m:any) => <details key={m.id}>

            <summary>Invitation from {roleName(m.sender === 'orchestrator' ? 'strategist' : m.sender)} · M{m.id}{m.waiting ? ' · Waiting for you' : ''}</summary>
            <pre>{m.text}</pre>
            {m.canWait && human.available && <button type="button"
              onClick={() => send('hold',{message:m.id,active:!m.waiting})}>
              {m.waiting ? 'Release conversation' : 'Ask this colleague to wait for me'}</button>}
            <form onSubmit={e => {
              e.preventDefault(); send('contribute',{text:new FormData(e.currentTarget).get('reply'),reply_to:m.id,to:['@'+m.sender]});
            }}>
              <textarea name="reply" required aria-label="Invitation reply" placeholder="Accept, decline, contribute or hand back…" />
              <button>Reply on Board</button>
            </form>
          </details>)}
      {section === 'People' && human.joined && <details><summary>My notes · {state.personal.length}</summary>
            {state.personal.map((n:any) => <pre key={n.created}>{n.text}</pre>)}
            <form onSubmit={e => {e.preventDefault(); const form=e.currentTarget;
              send('note',{text:new FormData(form).get('note')});}}>
              <textarea name="note" aria-label="New note" required placeholder="Notes stay out of agent prompts until shared on the Board."/>
              <button>Save note</button>
            </form>
          </details>}
    </fieldset>
  </div>;
}
