import { ChildProcess } from 'node:child_process'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ServerHandle } from './server'
import {
  checkMachine,
  type CommandOutput,
  detectGpu,
  downloadModel,
  FirstRunSetup,
  isPythonReady,
  isSetupDone,
  lockedTorchVersion,
  type MachineInfo,
  missingModels,
  needsSetup,
  parseNvidiaSmi,
  parseSseEvents,
  pythonCommands,
  type RunCommand,
  serverEnv,
  SETUP_DONE_FILE,
  type SetupDeps,
  SetupError,
  SetupRunner,
  type SetupState,
  torchVariant,
  uvEnv,
  VENV_MARKER_FILE,
  type SetupPaths,
} from './setup'

const LOCK = `version = 1

[[package]]
name = "tokenizers"
version = "0.22.1"

[[package]]
name = "torch"
version = "2.15.0"
source = { registry = "https://pypi.flatt.tech/simple/" }
`

function machine(overrides: Partial<MachineInfo> = {}): MachineInfo {
  return {
    platform: 'darwin',
    arch: 'arm64',
    memoryGb: 24,
    freeDiskGb: 120,
    gpu: { vendor: 'apple', name: 'Apple Silicon', vramGb: 24 },
    ...overrides,
  }
}

function json(body: unknown, status: number = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function sse(events: unknown[]): Response {
  const text = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
  return new Response(text, { headers: { 'Content-Type': 'text/event-stream' } })
}

function download(percent: number): unknown {
  return {
    stage: 'download',
    label: 'モデルをダウンロードしています',
    stage_percent: percent,
    overall_percent: percent,
  }
}

const DONE = { stage: 'done', label: 'できあがりました', stage_percent: 100, overall_percent: 100 }

describe('checkMachine', () => {
  it('passes a computer with 40GB free and 16GB of memory', () => {
    expect(checkMachine(machine({ freeDiskGb: 40, memoryGb: 16 }))).toEqual({ errors: [], warnings: [] })
  })

  it('stops when less than 40GB is free', () => {
    const result = checkMachine(machine({ freeDiskGb: 39.9 }))

    expect(result.errors).toEqual(['空き容量が足りません。いまの空き容量は 39.9GB で、40GB 以上が必要です。'])
    expect(result.warnings).toEqual([])
  })

  it('only warns when the memory is under 16GB', () => {
    const result = checkMachine(machine({ memoryGb: 8 }))

    expect(result.errors).toEqual([])
    expect(result.warnings).toEqual([
      'メモリが 8.0GB で、16GB より少ないです。生成が遅くなったり、途中で止まったりすることがあります。',
    ])
  })

  it('only warns about the free space when an earlier run went on', () => {
    const result = checkMachine(machine({ freeDiskGb: 12 }), { resumed: true })

    expect(result.errors).toEqual([])
    expect(result.warnings).toEqual(['空き容量が 12.0GB です。足りなくなると、ダウンロードが途中で止まります。'])
  })

  it('warns when there is no GPU', () => {
    const result = checkMachine(machine({ gpu: { vendor: 'none', name: null, vramGb: null } }))

    expect(result.errors).toEqual([])
    expect(result.warnings[0]).toContain('GPU が見つかりませんでした')
  })
})

describe('torchVariant', () => {
  it('picks CUDA only on Windows with an NVIDIA GPU', () => {
    const nvidia = { vendor: 'nvidia', name: 'RTX 4070', vramGb: 12 } as const
    expect(torchVariant(machine({ platform: 'win32', arch: 'x64', gpu: nvidia }))).toBe('cuda')
    expect(
      torchVariant(machine({ platform: 'win32', arch: 'x64', gpu: { vendor: 'none', name: null, vramGb: null } })),
    ).toBe('default')
    expect(torchVariant(machine({ platform: 'linux', arch: 'x64', gpu: nvidia }))).toBe('default')
    expect(torchVariant(machine())).toBe('default')
  })
})

describe('detectGpu', () => {
  it('reads the name and the memory from nvidia-smi', async () => {
    const run = vi.fn<CommandOutput>(async () => 'NVIDIA GeForce RTX 4070, 12282\n')

    const gpu = await detectGpu({ platform: 'win32', arch: 'x64', memoryGb: 32 }, run)

    expect(run).toHaveBeenCalledWith('nvidia-smi', ['--query-gpu=name,memory.total', '--format=csv,noheader,nounits'])
    expect(gpu.vendor).toBe('nvidia')
    expect(gpu.name).toBe('NVIDIA GeForce RTX 4070')
    expect(gpu.vramGb).toBeCloseTo(11.99, 2)
  })

  it('finds no GPU when nvidia-smi cannot be run', async () => {
    const gpu = await detectGpu({ platform: 'win32', arch: 'x64', memoryGb: 32 }, async () => null)

    expect(gpu).toEqual({ vendor: 'none', name: null, vramGb: null })
  })

  it('uses the shared memory on Apple silicon and nothing on Intel Macs', async () => {
    const run = vi.fn<CommandOutput>(async () => null)

    expect(await detectGpu({ platform: 'darwin', arch: 'arm64', memoryGb: 24 }, run)).toEqual({
      vendor: 'apple',
      name: 'Apple Silicon',
      vramGb: 24,
    })
    expect((await detectGpu({ platform: 'darwin', arch: 'x64', memoryGb: 16 }, run)).vendor).toBe('none')
    expect(run).not.toHaveBeenCalled()
  })

  it('ignores output it cannot read', () => {
    expect(parseNvidiaSmi('')).toBeNull()
    expect(parseNvidiaSmi('No devices were found')).toBeNull()
    expect(parseNvidiaSmi('RTX, [N/A]')).toBeNull()
  })
})

describe('the Python environment', () => {
  const paths: SetupPaths = {
    userData: '/ud',
    backendDir: '/app/backend',
    uv: '/app/uv',
    logFile: '/ud/logs/setup.log',
  }

  it('reads the torch version from uv.lock', () => {
    expect(lockedTorchVersion(LOCK)).toBe('2.15.0')
    expect(() => lockedTorchVersion('version = 1\n')).toThrow('torch is not in uv.lock')
  })

  it('syncs the locked models group with the bundled uv', () => {
    expect(pythonCommands(paths, 'default', '2.15.0')).toEqual([
      { command: '/app/uv', args: ['sync', '--frozen', '--no-dev', '--group', 'models'] },
    ])
  })

  it('puts the CUDA build of the same torch over it', () => {
    const commands = pythonCommands(paths, 'cuda', '2.15.0', 'win32')

    expect(commands).toHaveLength(2)
    expect(commands[1]).toEqual({
      command: '/app/uv',
      args: [
        'pip',
        'install',
        '--python',
        join('/ud', 'venv', 'Scripts', 'python.exe'),
        '--torch-backend',
        'auto',
        '--reinstall-package',
        'torch',
        'torch==2.15.0',
      ],
    })
  })

  it('keeps the environment, Python and data in userData', () => {
    const env = uvEnv('/ud', { PATH: '/bin' })
    expect(env).toMatchObject({
      PATH: '/bin',
      UV_PROJECT_ENVIRONMENT: join('/ud', 'venv'),
      UV_PYTHON_INSTALL_DIR: join('/ud', 'python'),
      PYTHONPYCACHEPREFIX: join('/ud', 'pycache'),
    })

    const server = serverEnv('/ud', { EHON_FAKE_MODELS: '1' })
    expect(server).toMatchObject({
      EHON_FAKE_MODELS: '1',
      UV_PROJECT_ENVIRONMENT: join('/ud', 'venv'),
      UV_NO_SYNC: '1',
      EHON_DATA_DIR: join('/ud', 'data'),
      PYTHONPYCACHEPREFIX: join('/ud', 'pycache'),
    })
  })
})

describe('missingModels', () => {
  it('lists the story and image models that are not downloaded', async () => {
    const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(
      json({
        device: 'mps',
        memory_gb: 24,
        fake_models: false,
        models: [
          { name: 'story', downloaded: true },
          { name: 'image', downloaded: false },
          { name: 'tts', downloaded: false },
        ],
      }),
    )

    expect(await missingModels('http://127.0.0.1:1', fetchFn)).toEqual(['image'])
    expect(fetchFn).toHaveBeenCalledWith('http://127.0.0.1:1/system')
  })
})

describe('parseSseEvents', () => {
  it('keeps an event that has not ended yet', () => {
    const { events, rest } = parseSseEvents('data: {"a":1}\n\ndata: {"b":')

    expect(events).toEqual([{ a: 1 }])
    expect(rest).toBe('data: {"b":')
  })
})

describe('downloadModel', () => {
  it('starts the job and reports its percent until done', async () => {
    const fetchFn = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json({ job_id: 'job1' }, 202))
      .mockResolvedValueOnce(sse([download(0), download(40), download(99), DONE]))
    const percents: number[] = []

    await downloadModel('http://127.0.0.1:1', 'image', (p) => percents.push(p), { fetch: fetchFn })

    expect(fetchFn.mock.calls[0]?.[0]).toBe('http://127.0.0.1:1/models/download')
    expect(fetchFn.mock.calls[0]?.[1]).toMatchObject({ method: 'POST', body: JSON.stringify({ name: 'image' }) })
    expect(fetchFn.mock.calls[1]?.[0]).toBe('http://127.0.0.1:1/jobs/job1/events')
    expect(percents).toEqual([0, 40, 99, 100])
  })

  it('fails with the message of the failed event', async () => {
    const fetchFn = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json({ job_id: 'job1' }, 202))
      .mockResolvedValueOnce(
        sse([
          download(10),
          { stage: 'failed', label: 'うまく作れませんでした', stage_percent: 0, message: 'network down' },
        ]),
      )

    await expect(downloadModel('http://x', 'story', () => undefined, { fetch: fetchFn })).rejects.toThrow(
      'network down',
    )
  })

  it('fails when the events stop before the job finishes', async () => {
    const fetchFn = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json({ job_id: 'job1' }, 202))
      .mockResolvedValueOnce(sse([download(10)]))

    await expect(downloadModel('http://x', 'story', () => undefined, { fetch: fetchFn })).rejects.toThrow(
      'ended before it finished',
    )
  })
})

describe('SetupRunner', () => {
  it('runs every step in order and finishes', async () => {
    const order: string[] = []
    const states: SetupState[] = []
    const runner = new SetupRunner(
      [
        { id: 'check', run: async () => void order.push('check') },
        {
          id: 'python',
          run: async (c) => {
            order.push('python')
            c.update({ message: 'Installed 70 packages' })
          },
        },
        {
          id: 'models',
          run: async (c) => {
            order.push('models')
            c.update({ percent: 50 })
          },
        },
        { id: 'launch', run: async () => void order.push('launch') },
      ],
      { onChange: (s) => states.push(s) },
    )

    expect(await runner.run()).toBe(true)

    expect(order).toEqual(['check', 'python', 'models', 'launch'])
    expect(runner.state.finished).toBe(true)
    expect(runner.state.steps.map((s) => [s.label, s.status])).toEqual([
      ['PCの確認', 'done'],
      ['Python 環境の準備', 'done'],
      ['モデルのダウンロード', 'done'],
      ['起動', 'done'],
    ])
    expect(states.some((s) => s.steps[2]?.status === 'running' && s.steps[2].percent === 50)).toBe(true)
  })

  it('stops at a failed step and shows why', async () => {
    const launch = vi.fn<() => Promise<void>>(async () => undefined)
    const runner = new SetupRunner([
      { id: 'check', run: async () => undefined },
      {
        id: 'python',
        run: async () => {
          throw new Error('uv sync failed (code: 2, signal: null)')
        },
      },
      { id: 'launch', run: launch },
    ])

    expect(await runner.run()).toBe(false)

    expect(launch).not.toHaveBeenCalled()
    expect(runner.state.finished).toBe(false)
    expect(runner.state.steps.map((s) => s.status)).toEqual(['done', 'failed', 'pending'])
    expect(runner.state.error).toBe('Python 環境の準備で止まりました。uv sync failed (code: 2, signal: null)')
  })

  it('shows a SetupError as it is', async () => {
    const runner = new SetupRunner([
      {
        id: 'check',
        run: async () => {
          throw new SetupError('空き容量が足りません。')
        },
      },
    ])

    await runner.run()

    expect(runner.state.error).toBe('空き容量が足りません。')
  })

  it('starts again from the failed step without the steps already done', async () => {
    const check = vi.fn<() => Promise<void>>(async () => undefined)
    const models = vi
      .fn<() => Promise<void>>()
      .mockRejectedValueOnce(new Error('connection reset'))
      .mockResolvedValueOnce(undefined)
    const runner = new SetupRunner([
      { id: 'check', run: check },
      { id: 'models', run: models },
    ])

    expect(await runner.run()).toBe(false)
    expect(await runner.run()).toBe(true)

    expect(check).toHaveBeenCalledTimes(1)
    expect(models).toHaveBeenCalledTimes(2)
    expect(runner.state.error).toBeNull()
    expect(runner.state.finished).toBe(true)
  })

  it('shares one run between calls made while it runs', async () => {
    let release = (): void => undefined
    const step = vi.fn<() => Promise<void>>(() => new Promise<void>((resolve) => (release = resolve)))
    const runner = new SetupRunner([{ id: 'check', run: step }])

    const first = runner.run()
    const second = runner.run()
    await vi.waitFor(() => expect(step).toHaveBeenCalled())
    release()

    expect(await first).toBe(true)
    expect(await second).toBe(true)
    expect(step).toHaveBeenCalledTimes(1)
  })

  it('stops when aborted', async () => {
    const controller = new AbortController()
    controller.abort(new Error('The app is quitting'))
    const step = vi.fn<() => Promise<void>>(async () => undefined)
    const runner = new SetupRunner([{ id: 'check', run: step }])

    expect(await runner.run(controller.signal)).toBe(false)
    expect(step).not.toHaveBeenCalled()
  })
})

describe('FirstRunSetup', () => {
  let userData: string
  let backendDir: string
  let paths: SetupPaths

  beforeEach(async () => {
    userData = await mkdtemp(join(tmpdir(), 'ehon-setup-'))
    backendDir = join(userData, 'backend')
    await mkdir(backendDir)
    await writeFile(join(backendDir, 'uv.lock'), LOCK)
    paths = { userData, backendDir, uv: '/app/uv', logFile: join(userData, 'logs', 'setup.log') }
  })

  afterEach(async () => {
    await rm(userData, { recursive: true, force: true })
  })

  function fakeServer(): ServerHandle {
    return {
      port: 1,
      apiBase: 'http://127.0.0.1:1',
      child: new ChildProcess(),
      stop: vi.fn<() => Promise<void>>(async () => undefined),
    }
  }

  // uv sync makes the environment folder, as the real one does.
  function fakeUv(): ReturnType<typeof vi.fn<RunCommand>> {
    return vi.fn<RunCommand>(async (_command, options) => {
      await mkdir(join(userData, 'venv'), { recursive: true })
      options.onLine?.('Installed 70 packages')
    })
  }

  // A server whose models are missing until they are downloaded.
  function fakeFetch(failImageOnce: boolean = false): ReturnType<typeof vi.fn<typeof fetch>> {
    const downloaded = new Set<string>()
    let imageFailed = false
    let pending = ''
    return vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/system')) {
        return json({
          models: ['story', 'image', 'tts'].map((name) => ({ name, downloaded: downloaded.has(name) })),
        })
      }
      if (url.endsWith('/models/download')) {
        pending = (JSON.parse(String(init?.body)) as { name: string }).name
        return json({ job_id: pending }, 202)
      }
      if (pending === 'image' && failImageOnce && !imageFailed) {
        imageFailed = true
        return sse([download(30), { stage: 'failed', label: '', stage_percent: 0, message: 'connection reset' }])
      }
      downloaded.add(pending)
      return sse([download(50), DONE])
    })
  }

  function setup(overrides: { machine?: MachineInfo; fetch?: typeof fetch; runCommand?: RunCommand } = {}): {
    setup: FirstRunSetup
    startServer: ReturnType<typeof vi.fn<SetupDeps['startServer']>>
  } {
    const startServer = vi.fn<SetupDeps['startServer']>(async () => fakeServer())
    return {
      setup: new FirstRunSetup({
        paths,
        startServer,
        detectMachine: async () => overrides.machine ?? machine(),
        runCommand: overrides.runCommand ?? fakeUv(),
        fetch: overrides.fetch ?? fakeFetch(),
        env: {},
      }),
      startServer,
    }
  }

  it('makes the environment, downloads the story and image models and writes setup_done.json', async () => {
    const runCommand = fakeUv()
    const fetchFn = fakeFetch()
    const { setup: s, startServer } = setup({ runCommand, fetch: fetchFn })

    expect(await isSetupDone(userData)).toBe(false)
    expect(await s.runner.run()).toBe(true)

    expect(runCommand).toHaveBeenCalledTimes(1)
    expect(runCommand.mock.calls[0]?.[0].args).toEqual(['sync', '--frozen', '--no-dev', '--group', 'models'])
    expect(runCommand.mock.calls[0]?.[1]).toMatchObject({ cwd: backendDir })
    const downloads = fetchFn.mock.calls.filter(([url]) => String(url).endsWith('/models/download'))
    expect(downloads.map(([, init]) => init?.body)).toEqual([
      JSON.stringify({ name: 'story' }),
      JSON.stringify({ name: 'image' }),
    ])
    expect(startServer).toHaveBeenCalledTimes(1)
    expect(startServer.mock.calls[0]?.[0]).toMatchObject({ UV_NO_SYNC: '1', EHON_DATA_DIR: join(userData, 'data') })
    expect(s.server).not.toBeNull()
    expect(await isSetupDone(userData)).toBe(true)
    expect(JSON.parse(await readFile(join(userData, SETUP_DONE_FILE), 'utf8'))).toMatchObject({ torch: 'default' })
    expect(await isPythonReady(paths, 'default')).toBe(true)
  })

  it('does not go on when the disk is too small', async () => {
    const runCommand = fakeUv()
    const { setup: s } = setup({ machine: machine({ freeDiskGb: 12 }), runCommand })

    expect(await s.runner.run()).toBe(false)

    expect(s.runner.state.steps.map((step) => step.status)).toEqual(['failed', 'pending', 'pending', 'pending'])
    expect(s.runner.state.error).toContain('空き容量が足りません')
    expect(runCommand).not.toHaveBeenCalled()
    expect(await isSetupDone(userData)).toBe(false)
  })

  it('goes on with a warning when it resumes with less than 40GB free', async () => {
    // The earlier run made the environment, which used up some of the space.
    await mkdir(join(userData, 'venv'))
    const { setup: s } = setup({ machine: machine({ freeDiskGb: 25 }) })

    expect(await s.runner.run()).toBe(true)

    expect(s.runner.state.warnings).toEqual([
      '空き容量が 25.0GB です。足りなくなると、ダウンロードが途中で止まります。',
    ])
    expect(await isSetupDone(userData)).toBe(true)
  })

  it('stops with less than 40GB free on the first run', async () => {
    const { setup: s } = setup({ machine: machine({ freeDiskGb: 25 }) })

    expect(await s.runner.run()).toBe(false)

    expect(s.runner.state.steps[0]?.status).toBe('failed')
    expect(s.runner.state.error).toContain('空き容量が足りません')
  })

  it('needs no setup right after it finished', async () => {
    expect(await needsSetup(paths)).toBe(true)
    const { setup: s } = setup()
    expect(await s.runner.run()).toBe(true)

    expect(await needsSetup(paths)).toBe(false)
  })

  it('needs the setup again when uv.lock changed', async () => {
    const { setup: s } = setup()
    await s.runner.run()

    await writeFile(join(backendDir, 'uv.lock'), LOCK.replace('2.15.0', '2.16.0'))

    expect(await needsSetup(paths)).toBe(true)
  })

  it('needs the setup again when the environment marker is gone', async () => {
    const { setup: s } = setup()
    await s.runner.run()

    await rm(join(userData, 'venv', VENV_MARKER_FILE))

    expect(await needsSetup(paths)).toBe(true)
  })

  it('needs the setup when setup_done.json is missing or unknown', async () => {
    const { setup: s } = setup()
    await s.runner.run()

    await writeFile(join(userData, SETUP_DONE_FILE), JSON.stringify({ torch: 'rocm' }))
    expect(await needsSetup(paths)).toBe(true)

    await rm(join(userData, SETUP_DONE_FILE))
    expect(await needsSetup(paths)).toBe(true)
  })

  it('goes on with a warning when the memory is small', async () => {
    const { setup: s } = setup({ machine: machine({ memoryGb: 8 }) })

    expect(await s.runner.run()).toBe(true)

    expect(s.runner.state.warnings[0]).toContain('メモリが 8.0GB')
  })

  it('installs the CUDA build on Windows with an NVIDIA GPU', async () => {
    const runCommand = fakeUv()
    const { setup: s } = setup({
      machine: machine({ platform: 'win32', arch: 'x64', gpu: { vendor: 'nvidia', name: 'RTX 4070', vramGb: 12 } }),
      runCommand,
    })

    expect(await s.runner.run()).toBe(true)

    expect(runCommand).toHaveBeenCalledTimes(2)
    expect(runCommand.mock.calls[1]?.[0].args).toContain('torch==2.15.0')
    expect(await isPythonReady(paths, 'cuda')).toBe(true)
  })

  it('continues a failed download from the model that failed', async () => {
    const fetchFn = fakeFetch(true)
    const { setup: s, startServer } = setup({ fetch: fetchFn })

    expect(await s.runner.run()).toBe(false)
    expect(s.runner.state.steps.map((step) => step.status)).toEqual(['done', 'done', 'failed', 'pending'])
    expect(s.runner.state.error).toBe('モデルのダウンロードで止まりました。connection reset')

    expect(await s.runner.run()).toBe(true)
    const downloads = fetchFn.mock.calls.filter(([url]) => String(url).endsWith('/models/download'))
    // The story model is not downloaded again.
    expect(downloads.map(([, init]) => init?.body)).toEqual([
      JSON.stringify({ name: 'story' }),
      JSON.stringify({ name: 'image' }),
      JSON.stringify({ name: 'image' }),
    ])
    expect(startServer).toHaveBeenCalledTimes(1)
  })

  it('reuses a ready environment after the app is opened again', async () => {
    const first = setup({ fetch: fakeFetch(true) })
    expect(await first.setup.runner.run()).toBe(false)

    // The app was closed during the download and opened again.
    const runCommand = fakeUv()
    const second = setup({ runCommand })
    expect(await second.setup.runner.run()).toBe(true)

    expect(runCommand).not.toHaveBeenCalled()
    expect(second.setup.runner.state.steps[1]?.message).toBe('できています')
  })

  it('makes the environment again when uv.lock changed', async () => {
    await mkdir(join(userData, 'venv'))
    await writeFile(join(userData, 'venv', VENV_MARKER_FILE), JSON.stringify({ lock_sha256: 'old', torch: 'default' }))

    expect(await isPythonReady(paths, 'default')).toBe(false)
  })

  it('starts the server again when it stopped after a failure', async () => {
    const fetchFn = fakeFetch(true)
    const { setup: s, startServer } = setup({ fetch: fetchFn })
    await s.runner.run()
    Object.assign(s.server?.child ?? {}, { exitCode: 1 })

    expect(await s.runner.run()).toBe(true)

    expect(startServer).toHaveBeenCalledTimes(2)
  })
})
