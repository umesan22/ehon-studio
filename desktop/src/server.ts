// Starts and stops the generation server (`python -m ehon serve`) as a child process.
// This module does not import electron, so it can be tested with plain Node.
import { spawn, type ChildProcess } from 'node:child_process'
import { createWriteStream } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import { createServer } from 'node:net'
import { dirname } from 'node:path'

export const SERVER_HOST = '127.0.0.1'
export const HEALTH_TIMEOUT_MS = 60_000
export const HEALTH_INTERVAL_MS = 500
export const STOP_GRACE_MS = 5_000

export type ServeCommand = {
  command: string
  args: string[]
}

export type ServerHandle = {
  port: number
  apiBase: string
  child: ChildProcess
  stop: () => Promise<void>
}

export type StartServerOptions = {
  /** Directory with backend/pyproject.toml. */
  cwd: string
  /** File that receives the server's stdout and stderr. */
  logFile: string
  uv?: string
  env?: NodeJS.ProcessEnv
  timeoutMs?: number
  /** Aborts the start (for example when the app quits). The server is stopped before rejecting. */
  signal?: AbortSignal
}

export function findFreePort(host: string = SERVER_HOST): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.unref()
    server.once('error', reject)
    server.listen(0, host, () => {
      const address = server.address()
      if (address === null || typeof address === 'string') {
        server.close()
        reject(new Error('Could not read the listening port'))
        return
      }
      const { port } = address
      server.close(() => resolve(port))
    })
  })
}

export function buildServeCommand(port: number, uv: string = 'uv'): ServeCommand {
  return { command: uv, args: ['run', 'python', '-m', 'ehon', 'serve', '--port', String(port)] }
}

export function apiBaseFor(port: number, host: string = SERVER_HOST): string {
  return `http://${host}:${port}`
}

export type WaitForHealthOptions = {
  timeoutMs?: number
  intervalMs?: number
  fetch?: typeof fetch
  signal?: AbortSignal
}

export async function waitForHealth(apiBase: string, options: WaitForHealthOptions = {}): Promise<void> {
  const timeoutMs = options.timeoutMs ?? HEALTH_TIMEOUT_MS
  const intervalMs = options.intervalMs ?? HEALTH_INTERVAL_MS
  const fetchFn = options.fetch ?? fetch
  const deadline = Date.now() + timeoutMs

  while (true) {
    options.signal?.throwIfAborted()
    const remaining = deadline - Date.now()
    if (remaining <= 0) {
      throw new Error(`The server did not become healthy within ${timeoutMs} ms`)
    }
    try {
      const response = await fetchFn(`${apiBase}/health`, { signal: AbortSignal.timeout(Math.min(remaining, 2_000)) })
      if (response.ok) {
        const body = (await response.json()) as { status?: unknown }
        if (body.status === 'ok') {
          return
        }
      }
    } catch {
      // Not listening yet; try again.
    }
    options.signal?.throwIfAborted()
    await sleep(Math.min(intervalMs, Math.max(0, deadline - Date.now())))
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function hasExited(child: ChildProcess): boolean {
  return child.exitCode !== null || child.signalCode !== null
}

function waitForExit(child: ChildProcess, ms: number): Promise<boolean> {
  if (hasExited(child)) {
    return Promise.resolve(true)
  }
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      child.off('exit', onExit)
      resolve(false)
    }, ms)
    const onExit = (): void => {
      clearTimeout(timer)
      resolve(true)
    }
    child.once('exit', onExit)
  })
}

function killTree(child: ChildProcess, signal: NodeJS.Signals, platform: NodeJS.Platform): void {
  if (child.pid === undefined || hasExited(child)) {
    return
  }
  if (platform === 'win32') {
    // taskkill /T reaches the whole tree (uv and the Python it started); /F forces it.
    const args = ['/pid', String(child.pid), '/T']
    if (signal === 'SIGKILL') {
      args.push('/F')
    }
    spawn('taskkill', args, { stdio: 'ignore', windowsHide: true }).once('error', (error) => {
      console.error(`taskkill failed: ${error.message}`)
    })
    return
  }
  try {
    // The child is a process group leader (spawned with detached: true).
    process.kill(-child.pid, signal)
  } catch {
    child.kill(signal)
  }
}

export async function stopServer(
  child: ChildProcess,
  graceMs: number = STOP_GRACE_MS,
  platform: NodeJS.Platform = process.platform,
): Promise<void> {
  if (hasExited(child)) {
    return
  }
  killTree(child, 'SIGTERM', platform)
  if (await waitForExit(child, graceMs)) {
    return
  }
  killTree(child, 'SIGKILL', platform)
  await waitForExit(child, graceMs)
}

export async function startServer(options: StartServerOptions): Promise<ServerHandle> {
  options.signal?.throwIfAborted()
  const port = await findFreePort()
  const apiBase = apiBaseFor(port)
  const { command, args } = buildServeCommand(port, options.uv)

  await mkdir(dirname(options.logFile), { recursive: true })
  options.signal?.throwIfAborted()
  const log = createWriteStream(options.logFile, { flags: 'a' })
  log.on('error', (error) => {
    console.error(`Could not write the server log: ${error.message}`)
  })
  let logClosed = false
  const note = (line: string): void => {
    if (!logClosed) {
      log.write(`[${new Date().toISOString()}] ${line}\n`)
    }
  }
  const closeLog = (): void => {
    if (!logClosed) {
      logClosed = true
      log.end()
    }
  }
  log.write('\n')
  note(`${command} ${args.join(' ')} (cwd: ${options.cwd})`)

  const child = spawn(command, args, {
    cwd: options.cwd,
    env: options.env ?? process.env,
    stdio: ['ignore', 'pipe', 'pipe'],
    detached: process.platform !== 'win32',
    windowsHide: true,
  })
  child.stdout?.pipe(log, { end: false })
  child.stderr?.pipe(log, { end: false })

  const exited = new AbortController()
  child.once('error', (error) => {
    note(`failed to start: ${error.message}`)
    exited.abort(error)
    // A process that never started emits no 'close'.
    if (child.pid === undefined) {
      closeLog()
    }
  })
  child.once('exit', (code, signal) => {
    note(`exited (code: ${code}, signal: ${signal})`)
    exited.abort(new Error(`The server exited (code: ${code}, signal: ${signal})`))
  })
  // 'close' comes after stdout and stderr are drained, so nothing is written after end.
  child.once('close', closeLog)

  const stop = (): Promise<void> => stopServer(child)

  const signals = options.signal ? [exited.signal, options.signal] : [exited.signal]
  try {
    await waitForHealth(apiBase, { timeoutMs: options.timeoutMs, signal: AbortSignal.any(signals) })
  } catch (error) {
    await stop()
    throw error
  }
  return { port, apiBase, child, stop }
}
