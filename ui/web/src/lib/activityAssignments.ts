/** Assignment describes this call. The role, Board address and run mode stay independent. */
const labels = {
  pipeline: 'Pipeline',
  turn: 'Hybrid turn',
  consultation: 'Consultation',
  research_branch: 'Research Branch',
  investigation: 'Investigation',
} as const;

type Job = { assignment?: keyof typeof labels; mode?: string; task?: string };
type Entry = Job & { call?: string; activity?: Job; role?: string; role_name?: string };

export function assignmentLabel(entry: Entry): string {
  const job = entry.activity ?? entry;
  const call = entry.call ?? '';
  const task = job.task || entry.task || '';
  // Helpers inherit their parent's activity metadata but perform a separate job.
  if (call.endsWith('_subagent')) return '';
  if (job.assignment) return labels[job.assignment] || '';
  if (call.startsWith('investigation_')) return labels.investigation;
  // turn_ names a colleague turn; old ledgers used hybrid_ for three different jobs.
  if (call.startsWith('turn_') || call.startsWith('hybrid_')) {
    if (/_Q[\da-f]{20}_\d+$/.test(call)) return labels.investigation;
    if (/^Hybrid · @/.test(task)) return labels.consultation;
    if (/^Hybrid branch · /.test(task) || /_j\d+_b\d+_\d+$/.test(call)) return labels.research_branch;
    if (/_j\d+_\d+$/.test(call)) return labels.consultation;
    return '';
  }
  if (/^(private_|exchange_|loose_|board_chat_)/.test(call)) return '';
  const mode = (job.mode || entry.mode || '').toLowerCase();
  if (mode === 'tight' || (!mode && /_a\d+_r\d+_p\d+$/.test(call))) return labels.pipeline;
  return '';
}

function describe(entry: Entry) {
  const assignment = assignmentLabel(entry);
  const raw = entry.task || entry.activity?.task || '';
  let task = assignment && !entry.activity?.assignment
    ? raw.replace(/^Hybrid (?:branch · |· @\w+ · )/, '') : raw;
  // Lead with the question, retaining the investigation ID for reference.
  if (assignment === labels.investigation) {
    const match = task.match(/^(Q[\da-f]{20}) · /);
    if (match) task = task.slice(match[0].length).replace(' / ' + match[1], '') + ' / ' + match[1];
  }
  const loose = (entry.mode || entry.activity?.mode || '').toLowerCase() === 'loose';
  const label = assignment && loose ? assignment + ' · Loose' : assignment;
  return { assignmentLabel: label, task };
}

const roleTitle = (name: string) => name?.replace(/^(Key|Detail) prover$/, '$1 Prover');

/** Decorate only the newly fetched snapshot, before either theme renders it. */
export function labelActivity(activity: any) {
  if (!activity) return;
  // A retry can reuse a call ID with a new task. Trace entries are newest first.
  const history = new Map<string, ReturnType<typeof describe>[]>();
  function decorate(event: any) {
    Object.assign(event, describe(event));
    event.role_name = roleTitle(event.role_name);
  }
  for (const event of activity.swimlane?.events ?? []) {
    decorate(event);
    if (event.assignmentLabel && !event.active && !event.waiting) {
      const calls = history.get(event.call) ?? [];
      calls.push({ assignmentLabel: event.assignmentLabel, task: event.task });
      history.set(event.call, calls);
    }
  }
  // JSON carries a second copy of the events grouped into timeline lanes.
  for (const lane of activity.swimlane?.lanes ?? []) {
    lane.events.forEach(decorate);
  }
  for (const row of activity.agents ?? []) {
    row.name = roleTitle(row.name);
    for (const active of row.active ?? []) Object.assign(active, describe(active));
    const current = row.active?.find((a: any) => !a.waiting_until);
    const job = current ?? (row.last && history.get(row.last.call)?.at(-1));
    if (!job?.assignmentLabel || row.waiting) continue;
    row.assignmentLabel = job.assignmentLabel;
    row.now_text = [job.assignmentLabel, job.task].filter(Boolean).join(' / ');
  }
  for (const call of activity.calls ?? []) Object.assign(call, history.get(call.call)?.pop());
}
