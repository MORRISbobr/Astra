// Explicit one-time installation, never an implicit network operation during play.
import { createHash } from 'node:crypto'
import { createReadStream, createWriteStream } from 'node:fs'
import { mkdir, rename, rm, stat } from 'node:fs/promises'
import { join } from 'node:path'
import { pipeline } from 'node:stream/promises'
import { fileURLToPath } from 'node:url'
import { SHA256, SIZE } from '../portable/inference.mjs'

const dir = fileURLToPath(new URL('../models/', import.meta.url))
export const file = join(dir, 'qwen.gguf')
const source =
  'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/' +
  '9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf'
export async function verifyLocal(path = file) {
  const size = await stat(path).catch((e) => {
    if (e.code !== 'ENOENT') throw e
  })
  if (!size) return false
  const hash = createHash('sha256')
  for await (const chunk of createReadStream(path)) hash.update(chunk)
  if (size.size !== SIZE || hash.digest('hex') !== SHA256)
    throw Error('Unexpected GGUF size or SHA-256: ' + path)
  return true
}

if (import.meta.main) {
  await mkdir(dir, { recursive: true })
  if (!(await verifyLocal())) {
    console.log('Downloading the local Qwen model (491 MB)…')
    const response = await fetch(source, { signal: AbortSignal.timeout(900000) })
    if (!response.ok || !response.body) throw Error('HTTP ' + response.status)
    const tmp = file + '.' + process.pid + '.part'
    try {
      await pipeline(response.body, createWriteStream(tmp, { flags: 'wx' }))
      if (!(await verifyLocal(tmp))) throw Error('Missing weights')
      await rename(tmp, file)
    } finally {
      await rm(tmp, { force: true })
    }
  }
  console.log('Qwen verified. Run npm start to use the model.')
}
