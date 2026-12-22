// Static application, installable PWA and double-click HTML. No CDN or network services.
import { mkdirSync, cpSync, readFileSync, writeFileSync, readdirSync, rmSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { createHash } from 'node:crypto'
import { root, sources } from './sources.mjs'
import { file as weights, verifyLocal } from './weights.mjs'

const read = (path) => readFileSync(path, 'utf8')
const encoded = (path) => readFileSync(path).toString('base64')
const web = join(root, '.build/web')
const runtime = join(web, 'runtime')
const index = join(web, 'index.html')
const assets = join(web, 'assets')
const engineDir = join(root, 'vendor/wasm32')
const py = join(root, 'node_modules/pyodide')
// Only regenerate this project's own build output.
rmSync(web, { recursive: true, force: true })
cpSync(join(root, 'frontend/dist'), web, { recursive: true })
mkdirSync(runtime)
for (const name of ['signal_spiel.mjs', 'signal_spiel.wasm'])
  cpSync(join(engineDir, name), join(runtime, name))
for (const name of [
  'pyodide.mjs',
  'pyodide.asm.mjs',
  'pyodide.asm.wasm',
  'python_stdlib.zip',
  'pyodide-lock.json',
])
  cpSync(join(py, name), join(runtime, name))
for (const name of ['worker.mjs', 'runtime.mjs', 'inference.mjs'])
  cpSync(join(root, 'portable', name), join(runtime, name))
const llama = join(root, 'node_modules/@wllama/wllama/esm')
cpSync(join(llama, 'index.js'), join(runtime, 'wllama.mjs'))
cpSync(join(llama, 'wasm/wllama.wasm'), join(runtime, 'wllama.wasm'))
const builtin = await verifyLocal()
writeFileSync(join(runtime, 'model.json'), JSON.stringify({ builtin }))
writeFileSync(join(runtime, 'sources.json'), JSON.stringify(sources))
const notices = readdirSync(join(root, 'licenses'))
  .filter((n) => n.endsWith('.txt'))
  .sort()
  .map((n) => read(join(root, 'licenses', n)))
  .join('\n\n')
writeFileSync(join(web, 'notices.txt'), notices)
const html = read(index).replace('<head>', '<head>\n  <meta name="astra-portable" content="1" />')
writeFileSync(
  index,
  html.replace(
    '</head>',
    [
      `  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'">`,
      '  <link rel="manifest" href="./app.webmanifest">',
      '  <link rel="apple-touch-icon" href="./icon-192.png">',
      '</head>',
    ].join('\n'),
  ),
)
writeFileSync(
  join(web, 'app.webmanifest'),
  JSON.stringify(
    {
      id: './',
      name: 'Astra · Напарник и тренер',
      short_name: 'Astra',
      lang: 'ru',
      start_url: './',
      scope: './',
      display: 'standalone',
      background_color: '#070709',
      theme_color: '#070709',
      icons: [192, 512].map((size) => ({
        src: 'icon-' + size + '.png',
        sizes: size + 'x' + size,
        type: 'image/png',
      })),
    },
    null,
    2,
  ),
)
const list = []
const stamp = createHash('sha256')
function files(path) {
  for (const entry of readdirSync(path, { withFileTypes: true })) {
    const file = join(path, entry.name)
    if (entry.isDirectory()) files(file)
    else {
      const rel = './' + relative(web, file).split(sep).join('/')
      list.push(rel)
      stamp.update(rel).update(readFileSync(file))
    }
  }
}
files(web)
// Weights stay outside the PWA precache and the self-contained HTML. They are
// read lazily from disk by Electron, or picked as a local file in Astra.html.
if (builtin) cpSync(weights, join(web, 'qwen.gguf'))
const worker =
  'const ASSETS=' +
  JSON.stringify(list) +
  ',REV="' +
  stamp.digest('hex').slice(0, 20) +
  '"\n' +
  read(join(root, 'portable/cache.js'))
writeFileSync(join(web, 'sw.js'), worker)

// Each worker loads its private interpreter from the embedded bytes. Audio
// data stays in the renderer. The file works without installing a server.
const bin = Object.fromEntries(
  readdirSync(runtime)
    .filter((n) => n !== 'worker.mjs')
    .map((n) => [n, encoded(join(runtime, n))]),
)
const phrases = JSON.parse(read(join(root, 'frontend/src/phrases.json')))
const narrators = JSON.parse(read(join(root, 'frontend/src/voices.json')))
const keys = narrators.flatMap(({ id }) => Object.keys(phrases).map((key) => id + '-' + key))
if (
  !keys.length ||
  new Set(keys).size !== keys.length ||
  keys.some((key) => !/^[a-zA-Z0-9_-]+$/.test(key)) ||
  readdirSync(join(web, 'voice')).length !== keys.length
)
  throw Error('Check voice files and frontend/src/voices.json')
const voice = Object.fromEntries(
  keys.map((key) => [key, encoded(join(web, 'voice', key + '.mp3'))]),
)
const program =
  'self.files=' + JSON.stringify(bin) + ';\n' + read(join(root, 'portable/inline-worker.js'))
const jsText = JSON.stringify({ voice, worker: program }).replaceAll('<', '\\u003c')
const single = html
  .replace('./symbol.svg', 'data:image/svg+xml;base64,' + encoded(join(web, 'symbol.svg')))
  .replace(/<link rel="stylesheet"[^>]+href="\.\/assets\/([^"]+)"[^>]*>/, (_match, name) => {
    const css = read(join(assets, name)).replace(
      /url\(\.\/([-\w.]+\.woff2)\)/g,
      (_match, file) => 'url(data:font/woff2;base64,' + encoded(join(assets, file)) + ')',
    )
    return '<style>' + css + '</style>'
  })
  .replace(
    /<script type="module"[^>]+src="\.\/assets\/([^"]+)"[^>]*><\/script>/,
    (_match, name) => {
      const script = read(join(assets, name)).replace(/<\/script/gi, '<\\/script')
      return (
        '<script>window.astraBundle=' +
        jsText +
        '</script><script type="module">' +
        script +
        '</script>'
      )
    },
  )
  .replace(
    '</body>',
    () =>
      '<div hidden id="licenses">' +
      notices.replaceAll('&', '&amp;').replaceAll('<', '&lt;') +
      '</div></body>',
  )
if (!single.includes('window.astraBundle=') || single.includes('href="./assets/'))
  throw Error('Inline bundling failed')
const hashes = Array.from(
  single.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g),
  (m) =>
    "'sha256-" + createHash('sha256').update(m[1].replace(/\r\n?/g, '\n')).digest('base64') + "'",
).join(' ')
const csp = `default-src 'none'; script-src ${hashes} 'wasm-unsafe-eval' blob:; style-src 'unsafe-inline'; connect-src data:; img-src data:; font-src data:; worker-src blob:; base-uri 'none'`
writeFileSync(
  join(root, '.build/Astra.html'),
  single.replace(
    '<head>',
    () => '<head><meta http-equiv="Content-Security-Policy" content="' + csp + '">',
  ),
)
console.log(
  'Offline app, ' +
    list.length +
    ' resources. Single HTML ' +
    (Buffer.byteLength(single) / 1048576).toFixed(1) +
    ' MiB.',
)
