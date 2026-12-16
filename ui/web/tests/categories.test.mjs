import test from 'node:test';
import assert from 'node:assert/strict';
import { handleOf, publicHandle, roleName } from '../src/lib/roles.ts';

test('public addresses route back to the correct agent or the Harness', () => {
  for (const [stored, name] of [['strategist','orchestrator'], ['orchestrator','harness'], ['strategist_2','strategist_2']]) {
    assert.equal(publicHandle(stored), name);
    assert.equal(handleOf('@' + name), stored);
  }
  assert.equal(handleOf('@strategist'), 'strategist');
  assert.equal(handleOf('@chair'), 'strategist');
  assert.equal(roleName('key_prover_a8_r3_p1', 'ST4'), 'Key Prover · ST4 · attempt 8 · revision 3 · proof 1');
});
