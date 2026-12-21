import { lead } from '../roles';
import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import { AgentVisualizer } from '../../vendor/agent-flow/components/agent-visualizer';
import { QedEventStream, setMain, useQedBridge } from '../../vendor/agent-flow/qed-bridge';
import { applyQedTheme } from '../../vendor/agent-flow/qed-theme';
import '../../vendor/agent-flow/agent-flow.css';

import { api } from '../api';
import { recordings, type Recording } from '../../vendor/agent-flow/qed-recording';

type Props = {projectId: string; activity: any};

type LogHandle = {getFile: () => Promise<File>};
const chooseLog = (window as Window & {showOpenFilePicker?: () => Promise<LogHandle[]>}).showOpenFilePicker;

function FlowSession({projectId, activity, recording, watching}: Props & {recording?: Recording; watching:boolean}) {
  const bridge = useQedBridge(projectId, 'This project', recording ? null : activity, recording?.events);
  const [file, setFile] = useState('');
  const [detail, setDetail] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const prefix = file.indexOf('/qed:');
  const source = prefix < 0 ? projectId :
    activity?.familyFlow?.projects?.find((p: any) => p.id === file.slice(0, prefix))?.projectId;
  const address = file.slice(prefix+1);
  useEffect(() => {
    if (recording || !file || !address.startsWith('qed:')) return;
    let cancelled = false;
    dialog.current?.showModal();
    setDetail('Loading…');
    async function read() {
      if (!source) throw new Error('This project is no longer linked.');
      const entry = await api.lookupLedger(source, address);
      const makers = entry.makers.map(m => '@' + m.author + ' · ' + m.call + ' · ' + m.ts);
      const body = entry.rel ? (await api.getFile(source, entry.rel)).content : entry.note;
      return [...makers, entry.rel, body && body.length >= 120000 ? 'File preview' : '',
        body ?? 'No preview available.'].filter(Boolean).join('\n\n');
    }
    read().then(result => { if (!cancelled) setDetail(result); },
      err => { if (!cancelled) setDetail(String(err)); });
    return () => { cancelled = true; };
  }, [file, source, address, recording]);
  const view = recording ? {...bridge, imported:true, recording:!watching} :
    {...bridge, bridgeOpenFile:setFile};
  return <div className="qed-flow-content">
    <AgentVisualizer bridge={view} emptyTitle="No calls yet" emptyHint="Agents appear here as soon as the first call starts." />
    <dialog ref={dialog} className="glass-card qed-flow-file" onClose={() => setFile('')} aria-label="Artifact preview">
      <button className="qed-flow-close" aria-label="Close preview" onClick={() => dialog.current?.close()}>×</button>
      <b>{file}</b><pre>{detail}</pre>
    </dialog>
  </div>;
}

export default function RunFlow({projectId, activity}: Props) {
  setMain(lead());
  const [scope, setScope] = useState('family');
  const [logs, setLogs] = useState<Recording[]>([]);
  const [error, setError] = useState('');
  const [generation, setGeneration] = useState(0);
  const picker = useRef<HTMLInputElement>(null);
  const projects = activity?.familyFlow?.projects ?? [];
  const child = projects.find((p:any) => scope === 'child/'+p.id);
  const recording = logs.find((_, i) => scope === 'log/'+i);
  const selected = child || recording || scope === 'root' ? scope : 'family';
  const snapshot = child ? {swimlane:{events:child.events}, messages:child.messages, flowUsage:child.usage,flowActions:child.actions,
    heartbeat:{state:child.active?'active':'ended'}} : selected === 'root' ? {...activity, familyFlow:undefined} : activity;

  const [logOpen,toggleLog]=useState(false);
  const [needle,find]=useState('');
  const [actionLimit,setActionLimit]=useState(200);
  const actionCount = (snapshot?.flowActions?.length ?? 0) +
    (snapshot?.familyFlow?.projects ?? []).reduce((n: number, p: any) => n + (p.actions?.length ?? 0), 0);
  const filteredActions = useMemo(() => {
    if (!logOpen) return [];
    const list = [...(snapshot?.flowActions??[]), ...(snapshot?.familyFlow?.projects??[]).flatMap((p:any)=>
      (p.actions??[]).map((e:any)=>({...e,project:p.label})))]
      .sort((a,b)=>b.at-a.at);
    const q = needle.trim().toLowerCase();
    return q ? list.filter(a=>[a.actor,a.tool,a.label,a.phase,a.project].join(' ').toLowerCase().includes(q)) : list;
  }, [logOpen, snapshot?.flowActions, snapshot?.familyFlow?.projects, needle]);
  const [watch, setWatch] = useState<{handle: LogHandle; text: string}>();
  useEffect(() => {
    if (!watch) return;
    let cancelled = false;
    let timer: number;
    async function poll() {
      if (!watch || cancelled) return;
      try {
        const file = await watch.handle.getFile();
        const text = await file.text();
        if (cancelled) return;
        if (!text.startsWith(watch.text)) throw new Error('File replaced. Reopen it to start a new replay.');
        if (text !== watch.text) {
          // Only accept complete rows while the producer is writing.
          const complete = text.slice(0,text.lastIndexOf('\n')+1);
          if (complete.length > watch.text.length) {
            setLogs(recordings(complete));
            setWatch({handle:watch.handle,text:complete});
            return;
          }
        }
        timer = window.setTimeout(poll, 1500);
      } catch(e) {
        if (!cancelled) { setError((e as Error).message); setWatch(undefined); }
      }
    }
    timer = window.setTimeout(poll, 1500);
    return () => { cancelled = true; window.clearTimeout(timer); };
  },[watch]);

  async function followLog() {
    if (!chooseLog) return;
    try {
      const [handle] = await chooseLog.call(window);
      await openLog(await handle.getFile(), handle);
    } catch(e) { if ((e as Error).name !== 'AbortError') setError((e as Error).message); }
  }

  async function openLog(file: File, handle?:LogHandle) {
    try {
      const text = await file.text();
      const loaded = recordings(text);
      setWatch(handle ? {handle,text} : undefined);
      setLogs(loaded);
      setGeneration(n => n + 1);
      setScope('log/0');
      setError('');
    } catch (e) { setError((e as Error).message); }
  }
  function download() {
    const events = new QedEventStream().update(snapshot, false);
    const url = URL.createObjectURL(new Blob(events.map(e => JSON.stringify(e)+'\n'), {type:'application/x-ndjson'}));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'qed-flow.jsonl';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const root = useRef<HTMLDivElement>(null);
  const [, repaint] = useReducer((n: number) => n + 1, 0);
  // QED's palette and fonts, read from its CSS tokens; read again when the theme switches.
  useState(() => applyQedTheme());
  useLayoutEffect(() => {
    const apply = () => {
      applyQedTheme(root.current ?? undefined);
      repaint();
    };
    apply();
    const watch = new MutationObserver(apply);
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-harness', 'class'] });
    return () => watch.disconnect();
  }, []);
  return (
    <div ref={root} className="qed-agent-flow act-flow-stage">
      <div className="qed-flow-tools">
        <select aria-label="Flow session" value={selected} onChange={e => setScope(e.target.value)}>
          <option value="family">{projects.length ? 'Entire family' : 'This project'}</option>
          {!!projects.length && <option value="root">This project only</option>}
          {projects.map((p:any) => <option key={p.id} value={'child/'+p.id}>{p.label} · {p.mode} · {p.state} · {p.id.slice(-7)}</option>)}
          {logs.map((log,i) => <option key={i} value={'log/'+i}>{watch ? 'Watching' : 'Replay'} · {log.id}</option>)}
        </select>
        {!recording&&<button aria-expanded={logOpen} onClick={()=>{toggleLog(!logOpen);setActionLimit(200);}}>Actions ({actionCount})</button>}
        <input hidden ref={picker} type="file" accept=".jsonl,.ndjson" onChange={e => {
          const file = e.target.files?.[0];
          e.target.value = '';
          if (file) void openLog(file);
        }} />
        <button onClick={() => picker.current?.click()}>Open JSONL</button>
        {chooseLog && !watch && <button onClick={followLog} title="Follow new events in a local Flow log">Watch JSONL</button>}
        {watch && <button onClick={() => {setWatch(undefined);setGeneration(n => n+1);}}>Stop watching</button>}
        {recording ? <button onClick={() => {setWatch(undefined);setLogs([]);setScope('family');}}>Close replay</button> :
          <button onClick={download} title="Save Flow events including Board text and artifact names"
            disabled={!snapshot?.messages?.length && !snapshot?.swimlane?.events?.length && !snapshot?.familyFlow?.projects?.length && !snapshot?.flowUsage?.length}>Export</button>}
        {error && <button role="alert" onClick={() => setError('')}>{error} ×</button>}
      </div>
      {logOpen&&!recording&&<aside className="qed-action-log" aria-label="Action log">
        <header><strong>Actions</strong><button onClick={()=>toggleLog(false)} aria-label="Close actions">×</button></header>
        <input aria-label="Search actions" placeholder="Agent, file or tool" value={needle} onChange={e=>{find(e.target.value);setActionLimit(200);}}/>
        <small>Observed files show their latest modification. Shell arguments and private reviews are omitted.</small>
        {!filteredActions.length&&<p>{actionCount ? 'No matching actions.' : 'No public actions recorded yet.'}</p>}
        {filteredActions.slice(0, actionLimit).map(a=>
          <details key={(a.project??'')+a.id}><summary><time>{new Date(a.at*1000).toLocaleTimeString()}</time> {a.project} {a.actor==='strategist'?lead():a.actor}
            <span className="qed-action-phase" data-phase={a.phase}>{a.phase}</span>
            <b>{a.tool} · {a.label}</b></summary>{new Date(a.at*1000).toLocaleString()} · {a.call||'Workspace'}</details>)}
        {filteredActions.length > actionLimit && (
          <button type="button" onClick={() => setActionLimit(n => n + 200)}>
            Show more ({filteredActions.length - actionLimit} remaining)
          </button>
        )}
      </aside>}
      <FlowSession key={JSON.stringify([projectId,selected,generation,lead()])} projectId={child?.projectId || projectId}
        activity={snapshot} recording={recording} watching={!!watch}/>
    </div>
  );
}
