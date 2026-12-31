// The Python compiler runs inside the worker's in-memory filesystem.
self.onmessage = async ({data: {input, mode, sample}}) => {
  try {
    const root = new URL('./', self.location.href).href;
    importScripts('pyodide.js');
    const [py, archive, tools] = await Promise.all([
      loadPyodide({indexURL:root}),
      fetch('compiler.zip').then(r => r.arrayBuffer()),
      fetch('fonttools.zip').then(r => r.arrayBuffer()),
    ]);
    py.unpackArchive(archive, 'zip');
    py.unpackArchive(tools, 'zip');
    py.FS.writeFile('input.ttf', new Uint8Array(input));
    py.globals.set('mode', mode);
    py.globals.set('sample', sample);
    self.postMessage({progress:'Converting outlines…'});
    const info = JSON.parse(py.runPython(py.FS.readFile('compile_font.py', {encoding:'utf8'})));
    if (info.error) return self.postMessage(info);
    const file = py.FS.readFile('output.inkfont');
    self.postMessage({info, file}, [file.buffer]);
  } catch (error) {
    console.error(error);
    self.postMessage({error:'Conversion failed. Try a different TrueType file or a smaller character set.'});
  }
};
