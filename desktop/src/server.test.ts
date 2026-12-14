import { spawn } from 'node:child_process'
import { chmod, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { apiBaseFor, buildServeCommand, findFreePort, startServer, stopServer, waitForHealth } from './server'

function jsonResponse(body: unknown, status: number = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('findFreePort', () => {
  it('returns a port that can be listened on', async () => {
    const port = await findFreePort()
    expect(port).toBeGreaterThan(0)
    expect(port).toBeLessThan(65536)

    const server = createServer()
    await new Promise<void>((resolve, reject) => {
      server.once('error', reject)
      server.listen(port, '127.0.0.1', resolve)
    })
    await new Promise<void>((resolve) => server.close(() => resolve()))
  })
})

describe('buildServeCommand', () => {
  it('runs `uv run python -m ehon serve --port <port>`', () => {
    expect(buildServeCommand(54321)).toEqual({
      command: 'uv',
      args: ['run', 'python', '-m', 'ehon', 'serve', '--port', '54321'],
    })
  })

  it('uses the given uv executable', () => {
    expect(buildServeCommand(8000, '/opt/uv/bin/uv').command).toBe('/opt/uv/bin/uv')
  })
})

describe('apiBaseFor', () => {
  it('points at the loopback address', () => {
    expect(apiBaseFor(54321)).toBe('http://127.0.0.1:54321')
  })
})

describe('waitForHealth', () => {
  it('resolves once /health returns ok', async () => {
    const fetchFn = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError('connection refused'))
      .mockResolvedValueOnce(jsonResponse({ detail: 'starting' }, 503))
      .mockResolvedValueOnce(jsonResponse({ status: 'ok', version: '0.1.0' }))

    await waitForHealth('http://127.0.0.1:1234', { fetch: fetchFn, intervalMs: 1, timeoutMs: 5_000 })

    expect(fetchFn).toHaveBeenCalledTimes(3)
    expect(fetchFn.mock.calls[0]?.[0]).toBe('http://127.0.0.1:1234/health')
  })

  it('rejects when /health does not succeed in time', async () => {
    const fetchFn = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('connection refused'))

    await expect(
      waitForHealth('http://127.0.0.1:1234', { fetch: fetchFn, intervalMs: 5, timeoutMs: 50 }),
    ).rejects.toThrow('did not become healthy within 50 ms')
    expect(fetchFn).toHaveBeenCalled()
  })

  it('waits 60 seconds by default', async () => {
    vi.useFakeTimers()
    try {
      const fetchFn = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('connection refused'))
      const waiting = waitForHealth('http://127.0.0.1:1234', { fetch: fetchFn })
      const outcome = waiting.then(
        () => 'resolved',
        () => 'rejected',
      )

      await vi.advanceTimersByTimeAsync(59_000)
      expect(await Promise.race([outcome, Promise.resolve('pending')])).toBe('pending')

      await vi.advanceTimersByTimeAsync(2_000)
      expect(await outcome).toBe('rejected')
    } finally {
      vi.useRealTimers()
    }
  })

  it('stops early when the signal is aborted', async () => {
    const fetchFn = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('connection refused'))
    const controller = new AbortController()
    controller.abort(new Error('server exited'))

    await expect(
      waitForHealth('http://127.0.0.1:1234', { fetch: fetchFn, signal: controller.signal }),
    ).rejects.toThrow('server exited')
  })
})

describe.skipIf(process.platform === 'win32')('stopServer', () => {
  it('stops a process that exits on SIGTERM', async () => {
    const child = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { detached: true })
    await stopServer(child, 2_000)
    expect(child.signalCode).toBe('SIGTERM')
  })

  it('kills a process that ignores SIGTERM after the grace period', async () => {
    const child = spawn(
      process.execPath,
      ['-e', "process.on('SIGTERM', () => {}); console.log('ready'); setInterval(() => {}, 1000)"],
      { detached: true, stdio: ['ignore', 'pipe', 'ignore'] },
    )
    await new Promise((resolve) => child.stdout?.once('data', resolve))

    const started = Date.now()
    await stopServer(child, 200)

    expect(child.signalCode).toBe('SIGKILL')
    expect(Date.now() - started).toBeGreaterThanOrEqual(150)
  })
})

describe.skipIf(process.platform === 'win32')('startServer', () => {
  it('stops the server when the start is aborted', async () => {
    const dir = await mkdtemp(join(tmpdir(), 'ehon-desktop-test-'))
    try {
      // Stands in for uv: records its PID, then stays alive without answering /health.
      const fakeUv = join(dir, 'fake-uv')
      const pidFile = join(dir, 'pid')
      await writeFile(
        fakeUv,
        `#!/bin/sh\necho $$ > "${pidFile}"\nexec "${process.execPath}" -e "setInterval(() => {}, 1000)"\n`,
      )
      await chmod(fakeUv, 0o755)

      const controller = new AbortController()
      const starting = startServer({
        cwd: dir,
        logFile: join(dir, 'server.log'),
        uv: fakeUv,
        signal: controller.signal,
      })
      // The shell may have created the file without writing the PID yet.
      const pid = await vi.waitFor(async () => {
        const value = Number((await readFile(pidFile, 'utf8')).trim())
        expect(Number.isInteger(value) && value > 0).toBe(true)
        return value
      })
      expect(() => process.kill(pid, 0)).not.toThrow()

      controller.abort(new Error('quitting'))

      await expect(starting).rejects.toThrow('quitting')
      expect(() => process.kill(pid, 0)).toThrow('ESRCH')
    } finally {
      await rm(dir, { recursive: true, force: true })
    }
  })
})
