import test from 'node:test';
import assert from 'node:assert/strict';
import { assignmentLabel, labelActivity } from '../src/lib/activityAssignments.ts';

test('classifies old jobs by assignment, independent of the project mode', () => {
  const cases = [
    ['key_prover_a8_r3_p1', 'tight', 'Pipeline'],
    ['hybrid_key_prover_j3_3', 'hybrid', 'Consultation'],
    ['hybrid_detail_prover_j3_b2_5', 'hybrid', 'Research Branch'],
    ['hybrid_key_prover_j3_Q0123456789abcdefabcd_1', 'hybrid', 'Investigation'],
    ['hybrid_key_prover_Q0123456789abcdefabcd_2', 'loose', 'Investigation'],
    ['hybrid_strategist_3', 'hybrid', ''],
    ['private_seminar_test', 'seminar', ''],
    ['exchange_interview_1', 'interview', ''],
    ['private_teacher_1', 'tight', ''],
    ['loose_prover_main_r1', 'loose', ''],
  ];
  for (const [call, mode, expected] of cases) {
    assert.equal(assignmentLabel({call, activity: {mode}}), expected, call);
  }
  const old = {call:'hybrid_key_prover_j3_b1_8', task:'Hybrid · @key_prover_j3_b1 · Check parity'};
  assert.equal(assignmentLabel(old), 'Consultation');
  assert.equal(assignmentLabel({...old, activity: {assignment:'investigation'}}), 'Investigation');
  assert.equal(assignmentLabel({call:'hybrid_key_prover_j3_3_subagent', activity:{assignment:'consultation'}}), '');
});

test('a running consultation keeps its handle and labels the grid, flow and timeline consistently', () => {
  const call = 'hybrid_key_prover_j3_3';
  const entry = {call, mode:'HYBRID', role_name:'Key prover', handle:'key_prover_j3',
    task:'Hybrid · @key_prover_j3 · Test the two-step escape lemma'};
  const data = {swimlane:{events:[{...entry}], lanes:[{events:[{...entry}]}]},
    agents:[{name:'Key prover',active:[{...entry}]}],calls:[{call}]};
  labelActivity(data);
  const row = data.agents[0];
  assert.equal(row.name, 'Key Prover');
  assert.equal(row.now_text, 'Consultation / Test the two-step escape lemma');
  assert.equal(row.active[0].handle, entry.handle);
  for (const e of [row.active[0], data.swimlane.events[0], data.swimlane.lanes[0].events[0], data.calls[0]]) {
    assert.equal(e.call, call);
    assert.equal(e.assignmentLabel, 'Consultation');
    assert.equal(e.task, 'Test the two-step escape lemma');
  }
});

test('history, waiting and simultaneous jobs retain their own status', () => {
  const event = {call:'hybrid_key_prover_j2_b1_3',task:'Hybrid branch · Try parity'};
  const loose = {call:'specialist',activity:{assignment:'investigation',mode:'loose',task:'Check a bound'}};
  const wait = {waiting:true,active:[{...event,waiting_until:30}],now_text:'Waiting for quota'};
  const data = {swimlane:{events:[event]}, agents:[{last:event},wait,{active:[loose,{...event}]}]};
  labelActivity(data);
  assert.equal(data.agents[0].now_text,'Research Branch / Try parity');
  assert.equal(wait.now_text,'Waiting for quota');
  assert.equal(loose.assignmentLabel,'Investigation · Loose');
  assert.equal(data.agents[2].active[1].assignmentLabel,'Research Branch');
});
