import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadRuntimeConfig, getGraphId } from './runtimeConfig.js';

const response = graph => async () => ({ ok: true, json: async () => ({ default_graph_id: graph }) });
test('uses deployment graph and accepts matching deep links', async () => {
  await loadRuntimeConfig(response('42'), '?graphid=42');
  assert.equal(getGraphId(), '42');
});
test('rejects a foreign graph instead of selecting a historical default', async () => {
  await assert.rejects(loadRuntimeConfig(response('42'), '?graphid=1'), /not available/);
});
test('stops initialization on missing or invalid configuration', async () => {
  await assert.rejects(loadRuntimeConfig(async () => ({ ok: false })), /unavailable/);
  await assert.rejects(loadRuntimeConfig(response('../bad')), /invalid/);
});
