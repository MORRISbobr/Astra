// Replay frozen native results through the exact interpreter and Wasm engine
// distributed with the UI. Timings are intentionally excluded from equality.
import { loadPyodide } from 'pyodide'
import makeEngine from '../vendor/wasm32/signal_spiel.mjs'
import { boot } from '../portable/runtime.mjs'
import { root, sources } from './sources.mjs'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const py = await loadPyodide()
await boot({ loadPyodide: async () => py, makeEngine, sources })
const program = readFileSync(join(root, 'tools/check_rows.py'), 'utf8')
py.runPython(program)
const verify = py.globals.get('check_csv')
for (const dir of ['reports', 'reports/linux_holdout']) {
  const rows = readFileSync(join(root, dir, 'games.csv'), 'utf8')
    .trim()
    .split(/\r?\n/)
  const header = rows.shift()
  const size = 100
  for (let i = 0; i < rows.length; i += size) {
    const block = rows.slice(i, i + size)
    const turns = verify([header, ...block].join('\n'))
    console.log(dir, i + block.length, '/', rows.length, 'matches,', turns, 'actions in this batch')
  }
}
verify.destroy()
