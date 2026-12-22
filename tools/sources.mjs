import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

export const root = fileURLToPath(new URL('../', import.meta.url))
const modules = [
  '__init__',
  'engine',
  'wasm',
  'view',
  'beliefs',
  'policies',
  'llm',
  'sessions',
  'replay',
  'portable',
]
export const sources = Object.fromEntries(
  [
    ...modules.map((n) => 'signal_ai/' + n + '.py'),
    'signal_ai/weights.json',
    'reports/llm/summary.json',
    'reports/llm/lesson.json',
  ].map((name) => [name, readFileSync(join(root, name), 'utf8')]),
)
