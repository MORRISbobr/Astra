// Desktop shell. Only packaged files are available to the isolated renderer.
const { app, BrowserWindow, Menu, protocol, session, dialog } = require('electron')
const { readFile } = require('node:fs/promises')
const { join, resolve, sep, extname } = require('node:path')
const root = app.isPackaged ? join(__dirname, '../web') : join(__dirname, '../.build/web')
const test = process.argv.includes('--self-test')
const mime = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css',
  '.mjs': 'text/javascript',
  '.js': 'text/javascript',
  '.wasm': 'application/wasm',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
  '.mp3': 'audio/mpeg',
  '.svg': 'image/svg+xml',
  '.json': 'application/json',
  '.png': 'image/png',
  '.webmanifest': 'application/manifest+json',
}
const domain = 'astra://app/'
const security =
  "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-src 'none'"
protocol.registerSchemesAsPrivileged([
  {
    scheme: 'astra',
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
      stream: true,
    },
  },
])
app.setName('Astra')
if (process.env.ASTRA_PROFILE) app.setPath('userData', resolve(process.env.ASTRA_PROFILE))
if (process.platform === 'win32') app.setAppUserModelId('org.astra.a1')
let main
async function serve(request) {
  try {
    const url = new URL(request.url)
    if (url.host !== 'app' || request.method !== 'GET') throw Error()
    const file = resolve(
      root,
      '.' + (url.pathname === '/' ? '/index.html' : decodeURIComponent(url.pathname)),
    )
    if (!file.startsWith(root + sep)) throw Error()
    const body = await readFile(file)
    return new Response(body, {
      headers: {
        'Content-Type': mime[extname(file)] || 'application/octet-stream',
        'Content-Security-Policy': security,
        'Cross-Origin-Opener-Policy': 'same-origin',
        'Cross-Origin-Embedder-Policy': 'require-corp',
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-cache',
      },
    })
  } catch {
    return new Response('Not found', { status: 404 })
  }
}
function open() {
  main = new BrowserWindow({
    title: 'Astra',
    width: 1220,
    height: 840,
    minWidth: 720,
    minHeight: 600,
    show: false,
    backgroundColor: '#09090b',
    autoHideMenuBar: true,
    icon: join(root, 'icon-512.png'),
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  })
  main.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  main.webContents.on('will-navigate', (event) => event.preventDefault())
  main.webContents.on('will-attach-webview', (event) => event.preventDefault())
  main.on('closed', () => {
    main = null
  })
  main.once('ready-to-show', () => {
    if (!test) main.show()
  })
  if (test) {
    const limit = setTimeout(() => {
      console.error('Self-test timed out')
      app.exit(2)
    }, 420000)
    main.webContents.on('console-message', (details) => {
      const message = details.message
      console.log(details.level, message)
      if (message?.startsWith('ASTRA_TEST_')) {
        clearTimeout(limit)
        app.exit(message === 'ASTRA_TEST_OK' ? 0 : 1)
      }
    })
  }
  const view =
    test && !app.isPackaged && process.argv.includes('--test-html')
      ? main.loadFile(join(root, '../Astra.html'), { query: { 'self-test': '1' } })
      : test && !app.isPackaged && process.argv.includes('--test-web')
        ? main.loadURL('http://127.0.0.1:8787/?self-test=1')
        : main.loadURL(domain + (test ? '?self-test=llm' : ''))
  view.catch((err) => {
    if (!test)
      dialog.showErrorBox(
        'Astra',
        'Не удалось открыть приложение. Проверьте, что архив распакован полностью.',
      )
    console.error(err)
    app.exit(1)
  })
}
if (!app.requestSingleInstanceLock()) app.quit()
else {
  app.on('second-instance', () => {
    if (!main) {
      if (app.isReady()) open()
      return
    }
    if (main.isMinimized()) main.restore()
    main.show()
    main.focus()
  })
  app.whenReady().then(() => {
    protocol.handle('astra', serve)
    session.defaultSession.setPermissionRequestHandler((_, __, reply) => reply(false))
    session.defaultSession.setPermissionCheckHandler(() => false)
    const template = [
      {
        label: 'Astra',
        submenu: [
          { role: 'about', label: 'Об игре' },
          { type: 'separator' },
          { role: 'quit', label: 'Выйти из игры' },
        ],
      },
      {
        label: 'Вид',
        submenu: [
          { role: 'reload', label: 'Обновить' },
          { role: 'resetZoom', label: 'Исходный размер' },
          { role: 'zoomIn', label: 'Увеличить' },
          { role: 'zoomOut', label: 'Уменьшить' },
          { role: 'togglefullscreen', label: 'Полный экран' },
        ],
      },
      {
        label: 'Окно',
        submenu: [
          { role: 'minimize', label: 'Свернуть' },
          { role: 'close', label: 'Закрыть' },
        ],
      },
    ]
    Menu.setApplicationMenu(Menu.buildFromTemplate(template))
    open()
    app.on('activate', () => {
      if (!main) open()
    })
  })
  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin' || test) app.quit()
  })
}
