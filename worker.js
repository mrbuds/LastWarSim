import { loadPyodide } from './pyodide/pyodide.mjs';
import { attach } from './native.js';
const ready = (async () => {
  const { version } = await (await fetch('./engine.json', { cache: 'no-cache' })).json();
  const [py, zip] = await Promise.all([loadPyodide({ indexURL: './pyodide/' }), fetch('./engine.zip?v=' + version).then((r) => r.arrayBuffer())]);
  py.unpackArchive(zip, 'zip', { extractDir: '/engine' });
  py.runPython("import sys; sys.path.insert(0, '/engine'); import web");
  await attach(py);
  return py.globals.get('web');
})();
self.onmessage = async ({ data }) => {
  try {
    const web = await ready;
    if (data.account) { web.load(data.account).destroy(); self.postMessage({ ready: true }); return; }
    const start = performance.now(), results = JSON.parse(web.batch(JSON.stringify(data.job)));
    self.postMessage({ id: data.id, results, ms: performance.now() - start });
  } catch (error) { self.postMessage({ id: data.id, error: String(error).slice(-400) }); }
};
