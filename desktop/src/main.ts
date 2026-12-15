import { app, BrowserWindow, dialog, ipcMain, net, protocol } from 'electron'
import { existsSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { APP_SCHEME, APP_URL, resolveAppFile } from './protocol.js'
import { startServer, type ServerHandle } from './server.js'
import { FirstRunSetup, needsSetup, serverEnv, type SetupPaths, type SetupState } from './setup.js'

const DEV_URL = 'http://localhost:5173'
const isDev = process.argv.includes('--dev')

// desktop/out/main.js -> repository root. In the packaged app, __dirname is
// Resources/app.asar/out, so this is Resources/, where desktop/electron-builder.yml
// puts backend/ and frontend/dist/.
const repoRoot = resolve(__dirname, '..', '..')
const backendDir = join(repoRoot, 'backend')
const frontendDist = join(repoRoot, 'frontend', 'dist')
// The app icon, made from frontend/public/favicon.svg. desktop/electron-builder.yml uses it too.
const iconPath = join(__dirname, '..', 'build', 'icon.png')
// uv is fetched by scripts/fetch_uv.mjs. desktop/electron-builder.yml puts it in Resources/uv/.
const uvDir = app.isPackaged ? join(process.resourcesPath, 'uv') : join(__dirname, '..', 'resources', 'uv')
const uvPath = join(uvDir, process.platform === 'win32' ? 'uv.exe' : 'uv')

let server: ServerHandle | null = null
let mainWindow: BrowserWindow | null = null
let quitting = false
let startup: AbortController | null = null
let launching: Promise<void> | null = null
let setup: FirstRunSetup | null = null
let setupRun: Promise<void> | null = null

// Read by the preload script each time the page loads.
type PageConfig = { apiBase: string | null; setup: boolean }
let pageConfig: PageConfig = { apiBase: null, setup: false }

// Must be called before the app is ready. `standard` gives the page a normal origin
// (app://ehon) and resolves /assets/... against it.
protocol.registerSchemesAsPrivileged([
  { scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } },
])

function serveFrontend(): void {
  protocol.handle(APP_SCHEME, async (request) => {
    const file = resolveAppFile(frontendDist, request.url)
    if (file === null) {
      return new Response('Not found', { status: 404 })
    }
    return net.fetch(pathToFileURL(file).toString())
  })
}

ipcMain.on('ehon:config', (event) => {
  event.returnValue = pageConfig
})
ipcMain.handle('ehon:setup:get-state', (): SetupState | null => setup?.runner.state ?? null)
ipcMain.on('ehon:setup:retry', () => {
  runSetup().catch((error: unknown) => console.error(error))
})

function sendSetupState(state: SetupState): void {
  mainWindow?.webContents.send('ehon:setup:state', state)
}

function createWindow(config: PageConfig): BrowserWindow {
  pageConfig = config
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
    window.loadURL(APP_URL).catch((error: unknown) => {
      if (quitting) return
      console.error(error)
      dialog.showErrorBox('画面を読み込めませんでした', String(error))
      app.quit()
    })
  }
  return window
}

function startAppServer(env: NodeJS.ProcessEnv, signal: AbortSignal): Promise<ServerHandle> {
  const logFile = join(app.getPath('logs'), 'server.log')
  return startServer({ cwd: backendDir, logFile, uv: uvPath, env, signal })
}

/** Runs (or continues) the first-run setup, then shows the app with its server. */
function runSetup(): Promise<void> {
  setupRun ??= finishSetup().finally(() => {
    setupRun = null
  })
  return setupRun
}

async function finishSetup(): Promise<void> {
  if (setup === null || startup === null) {
    return
  }
  const done = await setup.runner.run(startup.signal)
  if (!done || quitting) {
    // The setup page shows why and a button to try again.
    return
  }
  server = setup.server
  startup = null
  if (server === null || mainWindow === null) {
    return
  }
  pageConfig = { apiBase: server.apiBase, setup: false }
  mainWindow.reload()
}

async function launch(): Promise<void> {
  // Without a packaged app, macOS shows Electron's own icon in the Dock.
  // The packaged app has the icon from desktop/electron-builder.yml.
  if (!app.isPackaged) {
    app.dock?.setIcon(iconPath)
  }
  if (!isDev) {
    serveFrontend()
  }
  if (!existsSync(uvPath)) {
    dialog.showErrorBox('uv が見つかりません', `${uvPath} がありません。node scripts/fetch_uv.mjs で取得してください。`)
    app.exit(1)
    return
  }
  const userData = app.getPath('userData')
  const controller = new AbortController()
  startup = controller

  const paths: SetupPaths = { userData, backendDir, uv: uvPath, logFile: join(app.getPath('logs'), 'setup.log') }

  // Also after an update that changed uv.lock, or when venv/ was removed. Steps already done pass quickly.
  if (await needsSetup(paths)) {
    setup = new FirstRunSetup(
      {
        paths,
        startServer: startAppServer,
      },
      sendSetupState,
    )
    mainWindow = createWindow({ apiBase: null, setup: true })
    await runSetup()
    return
  }

  const logFile = join(app.getPath('logs'), 'server.log')
  try {
    server = await startAppServer(serverEnv(userData), controller.signal)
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
  mainWindow = createWindow({ apiBase: server.apiBase, setup: false })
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
      await setupRun?.catch(() => undefined)
      // A setup that was stopped may have started the server already.
      const running = server ?? setup?.server ?? null
      server = null
      if (setup !== null) setup.server = null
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
