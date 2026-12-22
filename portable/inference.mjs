// This file is used by the private game Worker. The model runs in a nested Worker.
// Never forward an arbitrary message from the UI to the language model.
export const MODEL = 'Qwen2.5-0.5B-Instruct · Q4_K_M'
export const SIZE = 491400032
export const SHA256 = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
const deadline = (job, ms, cancel) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(Error('timeout'))
      cancel?.()
    }, ms)
    Promise.resolve(job)
      .then(resolve, reject)
      .finally(() => clearTimeout(timer))
  })

export async function verify(file) {
  if (!(file instanceof Blob) || file.size !== SIZE) throw Error('weights')
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()))
  if (Array.from(digest, (b) => b.toString(16).padStart(2, '0')).join('') !== SHA256)
    throw Error('weights')
}

export function localModel({ library, wasm, builtin, weights, remember }) {
  let active,
    loading,
    working = false
  function stop() {
    const previous = active
    active = undefined
    if (previous) void previous.exit().catch(() => {})
  }
  async function load(file) {
    if (active) return
    if (loading) return loading
    loading = (async () => {
      const blob = file ?? ((await builtin) && weights ? await weights() : null)
      await verify(blob)
      const { Wllama } = await library()
      const module = new Wllama({ default: wasm }, { suppressNativeLog: true })
      // Do not fetch a compatibility build from an external CDN.
      module.setCompat(null)
      try {
        await deadline(
          module.loadModel([blob], {
            n_ctx: 512,
            n_batch: 256,
            n_gpu_layers: 0,
            warmup: false,
            n_threads: self.crossOriginIsolated
              ? Math.max(1, Math.min(4, navigator.hardwareConcurrency - 1))
              : 1,
          }),
          45000,
        )
        active = module
        if (!file && remember) void remember(blob).catch(() => {})
      } catch (e) {
        void module.exit().catch(() => {})
        throw e
      }
    })()
    try {
      await loading
    } finally {
      loading = undefined
    }
  }
  async function configure(path, body) {
    const packed = await builtin
    let error
    if (path === 'llm/load') {
      try {
        await load(body?.file)
      } catch (e) {
        error = ['weights', 'timeout'].includes(e?.message) ? e.message : 'unavailable'
      }
    }
    return {
      model: MODEL,
      available: packed || !!active,
      mode: packed ? 'builtin' : 'file',
      loaded: !!active,
      ...(error ? { error } : {}),
    }
  }
  async function choose(prompt) {
    const started = performance.now()
    const info = () => ({ model: MODEL, ms: Math.round(performance.now() - started) })
    if (working) return { ...info(), error: 'busy' }
    working = true
    try {
      await load()
      const abort = new AbortController()
      const result = await deadline(
        active.createChatCompletion({
          messages: [
            { role: 'system', content: prompt.system },
            { role: 'user', content: prompt.user },
          ],
          grammar: 'root ::= [' + prompt.labels + ']',
          temperature: 0,
          max_tokens: 1,
          cache_prompt: true,
          stream: false,
          abortSignal: abort.signal,
        }),
        18000,
        () => abort.abort(),
      )
      return {
        ...info(),
        text: result.choices[0].message.content,
        input: result.usage.prompt_tokens,
        output: result.usage.completion_tokens,
      }
    } catch (e) {
      stop()
      return { ...info(), error: e?.message === 'timeout' ? 'timeout' : 'unavailable' }
    } finally {
      working = false
    }
  }
  return { choose, configure }
}
