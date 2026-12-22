import { packager } from '@electron/packager'
import { cpSync, readFileSync, writeFileSync, mkdirSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { root } from './sources.mjs'

const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))
const platform = process.argv[2] || process.platform
const arch = process.argv[3] || process.arch
if (!['win32', 'darwin', 'linux'].includes(platform) || !['x64', 'arm64'].includes(arch))
  throw Error('Use win32, linux or darwin and x64 or arm64')
if (platform === 'darwin' && process.platform === 'win32')
  throw Error('Use macOS or Linux to preserve Mac symlinks')
const stage = join(root, '.build/stage-' + platform + '-' + arch)
rmSync(stage, { recursive: true, force: true })
mkdirSync(stage, { recursive: true })
const { name, version, description, productName, main } = pkg
writeFileSync(
  join(stage, 'package.json'),
  JSON.stringify({ name, version, description, productName, main }, null, 2),
)
cpSync(join(root, 'electron'), join(stage, 'electron'), { recursive: true })
cpSync(join(root, '.build/web'), join(stage, 'web'), { recursive: true })
const icon =
  platform === 'linux'
    ? join(stage, 'web/icon-512.png')
    : join(root, 'frontend/astra.' + (platform === 'darwin' ? 'icns' : 'ico'))
const result = await packager({
  dir: stage,
  out: join(root, '.build/apps'),
  name: productName,
  platform,
  arch,
  appVersion: version,
  appBundleId: 'org.astra.a1',
  darwinDarkModeSupport: true,
  asar: true,
  prune: false,
  overwrite: true,
  icon,
  electronZipDir: process.env.ASTRA_ELECTRON_ZIPS || undefined,
  electronVersion: pkg.devDependencies.electron,
  win32metadata: {
    CompanyName: 'Astra A1',
    ProductName: productName,
    FileDescription: description,
    OriginalFilename: 'Astra.exe',
  },
})
console.log(result.join('\n'))
