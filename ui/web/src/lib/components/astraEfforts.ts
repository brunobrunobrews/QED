// Older running Harness servers still return the generic Codex menu.
export function pickerEfforts(role?: { model_id: string; efforts: [string, string][] }): [string, string][] {
  if (!role?.model_id?.endsWith('-astra')) return role?.efforts ?? [];
  const levels: [string, string][] = [
    ['low', 'Light'], ['medium', 'Medium'], ['high', 'High'], ['xhigh', 'Extra High'],
  ];
  for (const [id, label] of role.efforts) {
    if (id === 'max' || id === 'ultra') levels.push([id, label]);
  }
  if (role.model_id === 'gpt-6.3-astra' || role.efforts.some(([id]) => id === 'persistent')) {
    levels.push(['persistent', 'Persistent']);
  }
  return levels;
}
