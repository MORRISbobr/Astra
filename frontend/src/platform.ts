// The distributed app uses a private worker. Development can use the native Python API.
declare global {
  interface Window {
    astraBundle?: { worker: string; voice: Record<string, string> }
  }
}

export const portable =
  typeof document !== 'undefined' && !!document.querySelector('meta[name=astra-portable]')
type Reply = { serial: number; data?: unknown; ready?: boolean; status?: number; error?: string }
let serial = 0
let startup: Promise<Worker> | undefined
const replies = new Map<number, (value: Reply) => void>()

function launch() {
  return new Promise<Worker>((resolve, reject) => {
    const inline = window.astraBundle?.worker
    const location = inline
      ? URL.createObjectURL(new Blob([inline], { type: 'text/javascript' }))
      : new URL('runtime/worker.mjs', document.baseURI).href
    const worker = new Worker(location, { type: 'module', name: 'Astra' })
    const timer = setTimeout(() => fail(new Error('Превышено время запуска')), 45000)
    function fail(error: unknown) {
      clearTimeout(timer)
      worker.terminate()
      startup = undefined
      for (const complete of replies.values())
        complete({ serial: 0, status: 500, error: 'Модуль игры остановлен' })
      replies.clear()
      reject(error)
    }
    worker.onerror = (event) => fail(event.error || new Error(event.message))
    worker.onmessage = ({ data }: MessageEvent<Reply>) => {
      if (data.ready !== undefined) {
        if (inline) URL.revokeObjectURL(location)
        clearTimeout(timer)
        if (data.ready) resolve(worker)
        else fail(new Error('Ошибка запуска OpenSpiel'))
      } else {
        replies.get(data.serial)?.(data)
        replies.delete(data.serial)
      }
    }
  })
}
export async function initialize() {
  if (!portable) return
  await (startup ??= launch())
}
export async function rpc(path: string, body?: object) {
  const worker = await (startup ??= launch())
  const id = ++serial
  return new Promise<Reply>((resolve) => {
    replies.set(id, resolve)
    worker.postMessage({ serial: id, path, body })
  })
}

export function clipURL(key: string) {
  const blob = window.astraBundle?.voice[key]
  return blob
    ? 'data:audio/mpeg;base64,' + blob
    : new URL('voice/' + key + '.mp3', document.baseURI).href
}
export function localGet(key: string) {
  try {
    return localStorage.getItem('astra.' + key)
  } catch {
    return null
  }
}
export function localSet(key: string, value: string | null) {
  try {
    if (value == null) localStorage.removeItem('astra.' + key)
    else localStorage.setItem('astra.' + key, value)
    return true
  } catch {
    return false
  }
}
