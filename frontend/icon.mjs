// Render our own vector favicon for Windows in several resolutions.
import { readFileSync, writeFileSync } from 'node:fs'
import { Resvg } from '@resvg/resvg-js'

const svg = readFileSync(new URL('./public/symbol.svg', import.meta.url))
const sizes = [16, 32, 48, 64, 128, 256]
const directory = Buffer.alloc(6 + 16 * sizes.length)
directory.writeUInt16LE(1, 2)
directory.writeUInt16LE(sizes.length, 4)
let offset = directory.length
const images = sizes.map((size, index) => {
  const png = new Resvg(svg, { fitTo: { mode: 'width', value: size } }).render().asPng()
  const at = 6 + index * 16
  directory[at] = directory[at + 1] = size % 256
  directory.writeUInt16LE(1, at + 4)
  directory.writeUInt16LE(32, at + 6)
  directory.writeUInt32LE(png.length, at + 8)
  directory.writeUInt32LE(offset, at + 12)
  offset += png.length
  return png
})
writeFileSync(new URL('./astra.ico', import.meta.url), Buffer.concat([directory, ...images]))
const iconDir = new URL('./public/', import.meta.url)
function pngAt(size) {
  return new Resvg(svg, { fitTo: { mode: 'width', value: size } }).render().asPng()
}
for (const size of [192, 512]) writeFileSync(new URL('icon-' + size + '.png', iconDir), pngAt(size))
const records = Object.entries({
  icp4: 16,
  icp5: 32,
  icp6: 64,
  ic07: 128,
  ic08: 256,
  ic09: 512,
  ic10: 1024,
}).map(([tag, size]) => {
  const pic = pngAt(size)
  const head = Buffer.alloc(8)
  head.write(tag)
  head.writeUInt32BE(pic.length + 8, 4)
  return Buffer.concat([head, pic])
})
const head = Buffer.alloc(8)
head.write('icns')
head.writeUInt32BE(8 + records.reduce((n, buf) => n + buf.length, 0), 4)
writeFileSync(new URL('./astra.icns', import.meta.url), Buffer.concat([head, ...records]))
