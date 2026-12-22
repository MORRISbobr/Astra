// A file: page cannot fetch neighbouring resources consistently. Serve this
// worker's own immutable embedded assets through an in-memory fetch adapter.
const decode = (name) => {
  const binary = atob(self.files[name])
  return Uint8Array.from(binary, (ch) => ch.charCodeAt(0))
}
const localImport = async (name) => {
  const url = URL.createObjectURL(new Blob([decode(name)], { type: 'text/javascript' }))
  try {
    return await import(url)
  } finally {
    URL.revokeObjectURL(url)
  }
}
const base = 'https://astra.invalid/'
self.fetch = async (input) => {
  const url = new URL(typeof input === 'string' ? input : (input.url ?? input))
  const name = url.pathname.slice(1)
  if (url.origin + '/' !== base || !Object.hasOwn(self.files, name))
    throw new Error('Missing local asset')
  const type = name.endsWith('.wasm')
    ? 'application/wasm'
    : name.endsWith('.json')
      ? 'application/json'
      : 'application/octet-stream'
  return new Response(decode(name), { headers: { 'content-type': type } })
}
const { localModel } = await localImport('inference.mjs')
const [
  { boot, startWorker },
  { loadPyodide },
  { default: makeEngine },
  { default: createPyodideModule },
] = await Promise.all(
  ['runtime.mjs', 'pyodide.mjs', 'signal_spiel.mjs', 'pyodide.asm.mjs'].map(localImport),
)
startWorker(
  boot({
    loadPyodide,
    makeEngine,
    sources: JSON.parse(new TextDecoder().decode(decode('sources.json'))),
    pyConfig: { indexURL: base, packageBaseUrl: base, createPyodideModule },
    engineConfig: { wasmBinary: decode('signal_spiel.wasm'), locateFile: (name) => base + name },
  }).then((handle) => {
    self.files = { 'wllama.mjs': self.files['wllama.mjs'], 'wllama.wasm': self.files['wllama.wasm'] }
    return handle
  }),
  localModel({
    library: () => localImport('wllama.mjs'),
    wasm: base + 'wllama.wasm',
    builtin: Promise.resolve(false),
  }),
)
