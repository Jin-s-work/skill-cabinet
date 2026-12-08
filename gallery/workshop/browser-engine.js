// The Python engine is shared across runs in this tab and loaded on first use.
window.runCabinetExample = (() => {
  const runtime = new URL('runtime/0.27.7/', document.baseURI).href;
  const modules = {dint:['check', 'file_grammar', 'closed_grammar', 'pins', 'polish'], seme:['model','review','compare'], submission:['requirements']};
  let engine;
  async function textResource(path) {
    const versions = {'engine/requirements.txt':'names2', 'engine/bridge.txt':'case1', 'engine/model.txt':'case1', 'engine/polish.txt':'voice2', 'engine/check.txt':'work-noun1'};
    const response = await fetch(versions[path] ? path + '?v=' + versions[path] : path);
    if (!response.ok) throw new Error('resource unavailable');
    return response.text();
  }
  async function start() {
    if (typeof loadPyodide === 'undefined') {
      await new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.onload = resolve;
        script.onerror = reject;
        script.src = runtime + 'pyodide.js';
        document.head.append(script);
      });
    }
    const py = await loadPyodide({indexURL:runtime});
    py.FS.mkdir('/cabinet');
    py.FS.writeFile('/cabinet/bridge.py', await textResource('engine/bridge.txt'));
    py.runPython("import sys, json\nsys.path.insert(0, '/cabinet')\nfrom bridge import run_example");
    return py;
  }
  return async function run(data) {
    engine ??= start().catch(error => {engine = undefined; throw error;});
    const py = await engine;
    for (const name of modules[data.tool]) {
      const path = '/cabinet/' + name + '.py';
      if (!py.FS.analyzePath(path).exists) py.FS.writeFile(path, await textResource('engine/' + name + '.txt'));
    }
    const {model: suppliedModel, ...request} = data;
    let model = 'null';
    if (request.tool === 'seme' && !['open_version','open_case'].includes(request.kind)) {
      model = suppliedModel ? JSON.stringify(suppliedModel) : await textResource('examples/club.json');
    }
    py.globals.set('request_json', JSON.stringify(request));
    py.globals.set('model_json', model);
    try {
      return JSON.parse(py.runPython("json.dumps(run_example(json.loads(request_json), json.loads(model_json)), ensure_ascii=False)"));
    } finally {
      py.globals.delete('request_json');
      py.globals.delete('model_json');
    }
  };
})();
