import type { totals } from '../../qed-recording'
import { formatTokens } from '../../lib/utils'

export function UsagePanel({data, close}:{data:ReturnType<typeof totals>; close:()=>void}) {
  return <aside className="glass-card qed-flow-usage" aria-label="Reported usage">
    <button className="qed-flow-close" onClick={close} aria-label="Close usage">×</button>
    <b>Usage through this point</b>
    <p>{data.tokens.toLocaleString()} tokens · {data.count} {data.count===1?'call':'calls'}</p>
    {data.cost>0 && <strong>${data.cost.toFixed(3)} reported{data.unknown ? ' · partial' : ''}</strong>}
    {!!data.unknown && <p>Price unavailable for {data.unknown} {data.unknown===1?'call':'calls'}.</p>}
    {!data.count && <p>No usage reported yet.</p>}
    {data.rows.map(row=><div className="qed-flow-row" key={JSON.stringify([row.agent,row.model])}>
      <strong>{row.agent}</strong>
      <span>{row.model} · {row.calls}×</span>
      <div>{formatTokens(row.input)} in · {formatTokens(row.output)} out {row.usd>0 && ' · $'+row.usd.toFixed(3)}</div>
      <progress max={Math.max(1,data.tokens)} value={row.input+row.output}/>
    </div>)}
  </aside>
}
