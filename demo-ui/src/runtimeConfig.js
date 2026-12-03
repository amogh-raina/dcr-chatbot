let runtime;

export async function loadRuntimeConfig(fetcher = globalThis.fetch, search = globalThis.location?.search || '') {
  const response = await fetcher('/api/config', { credentials: 'same-origin', cache: 'no-store' });
  if (!response.ok) throw new Error('The demo configuration is unavailable. Reload to try again.');
  const data = await response.json();
  const graph = String(data.default_graph_id || '');
  if (!/^\d+$/.test(graph)) throw new Error('The demo configuration is invalid.');
  const requested = new URLSearchParams(search).get('graphid');
  if (requested && requested !== graph) throw new Error('This graph is not available in this demo.');
  runtime = { graph };
  return runtime;
}

export function getGraphId() {
  if (!runtime) throw new Error('Load the demo configuration before opening a conversation.');
  return runtime.graph;
}
