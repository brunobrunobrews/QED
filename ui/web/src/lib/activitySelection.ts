type CallIdentity = { branch: string; call: string; start: number };

// Look up the latest row. Completed ledger times are rounded to whole seconds,
// while active heartbeat times include fractions of a second.
export function currentCall<T extends CallIdentity>(
  lanes: { branch: string; events: T[] }[], selected: CallIdentity | null,
): T | null {
  if (!selected) return null;
  const lane = lanes.find(l => l.branch === selected.branch);
  let closest: T | null = null;
  let distance = 2;
  for (const event of lane?.events ?? []) {
    const delta = Math.abs(event.start - selected.start);
    if (event.call === selected.call && delta < distance) {
      closest = event;
      distance = delta;
    }
  }
  return closest;
}
