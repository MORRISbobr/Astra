import phrases from './phrases.json' with { type: 'json' }
import type { Clip } from './coach.ts'

export type Pack = { name: string; clips: Record<Clip, [string, string]>; format: 'astra-voice-1' }
export function unpack(input: string): Pack {
  if (input.length > 28_000_000) throw Error('Размер файла превышает 28 МБ.')
  let pack: Pack
  try {
    pack = JSON.parse(input)
  } catch {
    throw Error('Выберите голосовой набор Astra с расширением .astra.')
  }
  if (
    !pack ||
    pack.format !== 'astra-voice-1' ||
    typeof pack.name !== 'string' ||
    !/^[\p{L}\p{N}_ -]{1,12}$/u.test(pack.name) ||
    !pack.name.trim() ||
    !pack.clips ||
    Object.keys(pack.clips).length !== Object.keys(phrases).length
  )
    throw Error('Проверьте версию и полноту набора.')
  for (const key of Object.keys(phrases) as Clip[]) {
    const row = pack.clips[key]
    if (!Array.isArray(row) || row.length !== 2 || row[0] !== phrases[key])
      throw Error('Текст набора отличается от текущей версии игры.')
    const data = row[1]
    if (
      typeof data !== 'string' ||
      data.length < 2700 ||
      data.length > 672000 ||
      data.length % 4 ||
      !/^[A-Za-z0-9+/]+={0,2}$/.test(data) ||
      !(data.startsWith('SUQz') || data.startsWith('/+') || data.startsWith('//'))
    )
      throw Error('В наборе повреждена запись.')
  }
  return pack
}
export function audioBytes(pack: Pack, key: Clip) {
  const decoded = atob(pack.clips[key][1])
  const data = new Uint8Array(decoded.length)
  for (let i = 0; i < decoded.length; i++) data[i] = decoded.charCodeAt(i)
  return data.buffer
}

export async function inspectPack(file: File) {
  if (file.size > 28_000_000) throw Error('Размер файла превышает 28 МБ.')
  const pack = unpack(await file.text())
  const ctx = new OfflineAudioContext(1, 24000, 24000)
  for (const k of Object.keys(phrases) as Clip[]) {
    const audio = await ctx.decodeAudioData(audioBytes(pack, k))
    if (
      audio.duration < 0.45 ||
      audio.duration > 15 ||
      !audio.getChannelData(0).some((x) => Math.abs(x) > 0.01)
    )
      throw Error('В наборе пустая или повреждённая запись.')
  }
  return pack
}

// One replaceable, local audio slot kept apart from game saves. Only plain
// MP3 bytes are decoded. A pack never provides executable code or URLs.
export function userRecording(pack?: Pack) {
  return new Promise<Pack | null>((resolve, reject) => {
    const req = indexedDB.open('astra-narration', 1)
    req.onupgradeneeded = () => req.result.createObjectStore('audio')
    req.onerror = () => reject(req.error)
    req.onblocked = () => reject(Error('База голосов недоступна'))
    req.onsuccess = () => {
      const db = req.result
      const tx = db.transaction('audio', pack ? 'readwrite' : 'readonly')
      const table = tx.objectStore('audio')
      const request = pack ? table.put(JSON.stringify(pack), 'voice') : table.get('voice')
      tx.oncomplete = () => {
        db.close()
        if (pack) {
          resolve(pack)
          return
        }
        try {
          resolve(typeof request.result === 'string' ? unpack(request.result) : null)
        } catch {
          resolve(null)
        }
      }
      tx.onabort = () => {
        db.close()
        reject(tx.error)
      }
    }
  })
}
