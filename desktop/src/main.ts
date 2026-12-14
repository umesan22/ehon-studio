import { app, BrowserWindow, dialog, ipcMain } from 'electron'
import { join, resolve } from 'node:path'
import { startServer, type ServerHandle } from './server.js'

const DEV_URL = 'http://localhost:5173'
const isDev = process.argv.includes('--dev')

// desktop/out/main.js -> repository root.
const repoRoot = resolve(__dirname, '..', '..')
const backendDir = join(repoRoot, 'backend')
// The app icon, made from frontend/public/favicon.svg. Task23 uses it for the dmg / exe too.
const iconPath = join(__dirname, '..', 'build', 'icon.png')

let server: ServerHandle | null = null
let mainWindow: BrowserWindow | null = null
let quitting = false
let startup: AbortController | null = null
let launching: Promise<void> | null = null

function createWindow(apiBase: string): BrowserWindow {
  ipcMain.on('ehon:api-base', (event) => {
    event.returnValue = apiBase
  })
  const window = new BrowserWindow({
    width: 1280,
    height: 860,
    show: false,
    icon: iconPath,
    webPreferences: {
      preload: join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  window.once('ready-to-show', () => window.show())
  window.on('closed', () => {
    mainWindow = null
  })
  if (isDev) {
    window.loadURL(DEV_URL).catch((error: unknown) => {
      if (quitting) return
      console.error(error)
      dialog.showErrorBox(
        '画面を読み込めませんでした',
        `${DEV_URL} を読み込めませんでした。先に別の端末で cd frontend && npm run dev を起動してください。`,
      )
      app.quit()
    })
  } else {
    window.loadFile(join(repoRoot, 'frontend', 'dist', 'index.html')).catch((error: unknown) => {
      if (quitting) return
      console.error(error)
      dialog.showErrorBox('画面を読み込めませんでした', String(error))
      app.quit()
    })
  }
  return window
}

async function launch(): Promise<void> {
  // Without a packaged app, macOS shows Electron's own icon in the Dock.
  app.dock?.setIcon(iconPath)
  const logFile = join(app.getPath('logs'), 'server.log')
  const controller = new AbortController()
  startup = controller
  try {
    server = await startServer({ cwd: backendDir, logFile, signal: controller.signal })
  } catch (error) {
    if (controller.signal.aborted) {
      // The app is quitting; startServer() has already stopped the server.
      return
    }
    console.error(error)
    dialog.showErrorBox('生成サーバーを起動できませんでした', `ログの場所: ${logFile}`)
    app.exit(1)
    return
  } finally {
    startup = null
  }
  if (quitting) {
    // before-quit stops the server once this function returns.
    return
  }
  mainWindow = createWindow(server.apiBase)
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore()
      }
      mainWindow.focus()
    }
  })

  app.on('window-all-closed', () => {
    app.quit()
  })

  app.on('before-quit', (event) => {
    if (quitting || (server === null && startup === null)) {
      return
    }
    event.preventDefault()
    quitting = true
    startup?.abort(new Error('The app is quitting'))
    const shutdown = async (): Promise<void> => {
      await launching?.catch(() => undefined)
      const running = server
      server = null
      await running?.stop()
    }
    void shutdown().finally(() => app.quit())
  })

  // Ctrl+C in the `npm run dev` terminal: quit through before-quit so the server stops too.
  for (const signal of ['SIGINT', 'SIGTERM'] as const) {
    process.on(signal, () => app.quit())
  }

  launching = app.whenReady().then(launch)
  launching.catch((error: unknown) => console.error(error))
}
