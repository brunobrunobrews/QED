import test from 'node:test';
import assert from 'node:assert/strict';
import { currentCall } from '../src/lib/activitySelection.ts';

test('a selected Judge follows the live call into its completed ledger entry', () => {
  const selection = { branch: 'b1', call: 'strategy_judge_a7_ST8', start: 100.7 };
  const live = { ...selection, active: true };
  const completed = { ...selection, start: 100, active: false, ok: true };
  const lanes = (...events) => [{ branch: 'b1', events }];
  assert.equal(currentCall(lanes(live), selection), live);
  assert.equal(currentCall(lanes(completed), selection), completed);
  assert.equal(currentCall(lanes({ ...live, start: 500 }), selection), null);
  assert.equal(currentCall([{ branch: 'b2', events: [live] }], selection), null);
  assert.equal(currentCall([], selection), null);
});
