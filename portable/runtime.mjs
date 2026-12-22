// The same Python policy, inference, session logic and replay audit run in every build.
export async function boot({ loadPyodide, makeEngine, sources, pyConfig, engineConfig }) {
  const [python, engine, files] = await Promise.all([
    loadPyodide(pyConfig),
    makeEngine(engineConfig),
    sources,
  ])
  python.registerJsModule('astra_wasm', { engine })
  python.FS.mkdirTree('/app/signal_ai')
  python.FS.mkdirTree('/app/reports/llm')
  for (const [file, text] of Object.entries(files))
    python.FS.writeFile('/app/' + file, text, { encoding: 'utf8' })
  const handle = python.runPython(
    [
      'import sys',
      'sys.path.insert(0,"/app")',
      'from signal_ai.portable import handle',
      'from signal_ai.engine import Game',
      'assert Game(87).view(0).other == (8,13,8,17,2)',
      'handle',
    ].join('\n'),
  )
  return (path, body = null, saved = '', answer = null) =>
    JSON.parse(handle(path, JSON.stringify(body), saved, answer ? JSON.stringify(answer) : ''))
}

// Conditional put so that two tabs cannot submit the same turn simultaneously.
export function storage(database) {
  const memory = new Map()
  const online = new Promise((resolve) => {
    try {
      const request = database().open('astra-records', 1)
      request.onupgradeneeded = () => request.result.createObjectStore('games')
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => resolve(null)
      request.onblocked = () => resolve(null)
    } catch {
      resolve(null)
    }
  })
  async function get(id) {
    const db = await online
    if (!db) return memory.get(id)
    return new Promise((resolve, reject) => {
      const read = db.transaction('games').objectStore('games').get(id)
      read.onsuccess = () => resolve(read.result)
      read.onerror = () => reject(read.error)
    })
  }
  async function put(id, expected, save) {
    const db = await online
    if (!db) {
      if (memory.get(id) !== expected) return false
      memory.set(id, save)
      return true
    }
    return new Promise((resolve, reject) => {
      const txn = db.transaction('games', 'readwrite')
      const table = txn.objectStore('games')
      const read = table.get(id)
      let ok = false
      read.onsuccess = () => {
        if (read.result !== expected) return
        table.put(save, id)
        ok = true
      }
      txn.oncomplete = () => resolve(ok)
      txn.onabort = () => reject(txn.error)
    })
  }
  return { get, put, persistent: online.then(Boolean) }
}

// A two-pass move has one commit. During inference no private position, partner prompt or
// restoration record crosses the Worker boundary. Repeat the same validated request
// on the same saved revision, then use the existing conditional write.
export async function play(handle, model, path, body, before) {
  const first = handle(path, body, before)
  if (!first.prompt) return first
  let answer
  try {
    answer = await model.choose(first.prompt)
  } catch {
    answer = { error: 'unavailable' }
  }
  return handle(path, body, before, answer || { error: 'invalid' })
}

export function startWorker(ready, model) {
  const records = storage(() => self.indexedDB)
  self.onmessage = async ({ data: { serial, path, body } }) => {
    try {
      const handle = await ready
      if (path === 'llm' || path === 'llm/load') {
        const data = await model.configure(path, body)
        self.postMessage({ serial, data })
        return
      }
      if (path === 'games' && !(await model.configure('llm')).loaded) {
        self.postMessage({ serial, status: 503, error: 'Сначала загрузите модель.' })
        return
      }
      const id = /^games\/([0-9a-f]{32})(?:\/|$)/.exec(path)?.[1]
      const before = id ? await records.get(id) : undefined
      const { data, save, status, error } = await play(handle, model, path, body, before)
      if (save && !(await records.put(data.id, before, save))) {
        self.postMessage({ serial, status: 409, error: 'Партия уже изменилась' })
        return
      }
      if (data?.id && !(await records.persistent)) data.temporary = true
      self.postMessage({ serial, data, status, error })
    } catch (error) {
      console.error('Astra worker:', error)
      self.postMessage({
        serial,
        status: 500,
        error: 'Не удалось загрузить игру или сохранение. Перезапустите приложение.',
      })
    }
  }
  ready
    .then(() => self.postMessage({ ready: true }))
    .catch((error) => {
      console.error('Astra init:', error)
      self.postMessage({ ready: false })
    })
}
