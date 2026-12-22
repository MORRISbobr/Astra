import { loadPyodide } from './pyodide.mjs'
import makeEngine from './signal_spiel.mjs'
import createPyodideModule from './pyodide.asm.mjs'
import { boot, startWorker } from './runtime.mjs'
import { localModel, SHA256 } from './inference.mjs'

const root = new URL('./', import.meta.url).href
// The desktop reads its packaged model. Web builds can cache verified weights on first use.
const cacheWeb = /^https?:/.test(root) && 'caches' in self
const url = new URL('../qwen.gguf', root).href
const bucket = 'astra-gguf-' + SHA256
let hit = false
startWorker(
  boot({
    loadPyodide,
    makeEngine,
    sources: fetch(root + 'sources.json').then((r) => r.json()),
    pyConfig: { indexURL: root, packageBaseUrl: root, createPyodideModule },
    engineConfig: { locateFile: (name) => root + name },
  }),
  localModel({
    library: () => import('./wllama.mjs'),
    wasm: root + 'wllama.wasm',
    builtin: fetch(root + 'model.json')
      .then((r) => r.json())
      .then((m) => m.builtin)
      .catch(() => false),
    weights: async () => {
      if (cacheWeb) {
        const cached = await caches
          .open(bucket)
          .then((c) => c.match(url))
          .catch(() => undefined)
        if (cached) {
          hit = true
          return cached.blob()
        }
      }
      hit = false
      const response = await fetch(url)
      if (!response.ok) throw Error('weights')
      return response.blob()
    },
    remember: async (blob) => {
      if (cacheWeb && !hit) await (await caches.open(bucket)).put(url, new Response(blob))
    },
  }),
)
