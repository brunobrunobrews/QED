import { useState } from 'react'
import type { totals } from '../../qed-recording'
import { formatTokens } from '../../lib/utils'

export function UsagePanel({data, close}:{data:ReturnType<typeof totals>; close:()=>void}) {
  const [activity, byActivity]=useState(false)
  return <aside className="glass-card qed-flow-usage" aria-label="Reported usage">
    <button className="qed-flow-close" onClick={close} aria-label="Close usage">×</button>
    <b>Usage through this point</b>
    <p>{data.tokens.toLocaleString()} tokens · {data.count} {data.count===1?'call':'calls'}</p>
    <p>{formatTokens(data.tokens-data.output)} new input · {formatTokens(data.output)} output<br/>
      {formatTokens(data.cached)} cache reads tracked separately</p>
    {!!data.uncertain && <p role="note">{data.uncertain} Codex receipts lack a session match. Totals may include repeated or cached input.</p>}
    {data.cost>0 && <strong>${data.cost.toFixed(3)} reported{data.unknown ? ' · partial' : ''}</strong>}
    {!!data.unknown && <p>Price unavailable for {data.unknown} {data.unknown===1?'call':'calls'}.</p>}
    {!data.count && <p>No usage reported yet.</p>}
    {!!data.count && <div className="qed-usage-tabs">
      <button aria-pressed={!activity} onClick={()=>byActivity(false)}>By agent</button>
      <button aria-pressed={activity} onClick={()=>byActivity(true)}>By activity</button>
    </div>}
    {!!data.count && <small>Bars show shares of new input and output tokens. Quota is measured account-wide.</small>}
    {(activity?data.activities:data.rows).map(row=><div className="qed-flow-row" key={JSON.stringify([row.agent,row.model])}>
      <strong>{row.agent}</strong>
      <span>{row.model && row.model+' · '}{row.calls} {row.calls===1?'call':'calls'} · {formatTokens(row.cached)} cached</span>
      <div>{formatTokens(row.input)} in · {formatTokens(row.output)} out {row.usd>0 && ' · $'+row.usd.toFixed(3)}</div>
      <progress max={Math.max(1,data.tokens)} value={row.input+row.output}/>
    </div>)}
  </aside>
}
