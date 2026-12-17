// First-run setup: check the computer, make the Python environment, download the models.
// The steps are shown on the setup page (frontend/src/pages/SetupPage/).
// This module does not import electron, so it can be tested with plain Node.
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { createWriteStream, type WriteStream } from 'node:fs'
import { mkdir, readFile, stat, statfs, writeFile } from 'node:fs/promises'
import { arch, platform, totalmem } from 'node:os'
import { dirname, join } from 'node:path'
import type { ServerHandle } from './server.js'

export const MIN_FREE_DISK_GB = 40
export const MIN_MEMORY_GB = 16
export const SETUP_DONE_FILE = 'setup_done.json'
/** Written into the Python environment once it is ready. */
export const VENV_MARKER_FILE = 'ehon_setup.json'
/** Downloaded on first run. The speech model is downloaded when a page is first read aloud. */
export const SETUP_MODELS = ['story', 'image'] as const
export type SetupModel = (typeof SETUP_MODELS)[number]

const GIB = 1024 ** 3
const NVIDIA_SMI_ARGS = ['--query-gpu=name,memory.total', '--format=csv,noheader,nounits']

export type StepId = 'check' | 'python' | 'models' | 'launch'
export type StepStatus = 'pending' | 'running' | 'done' | 'failed'

export const STEP_LABELS: Record<StepId, string> = {
  check: 'PCの確認',
  python: 'Python 環境の準備',
  models: 'モデルのダウンロード',
  launch: '起動',
}

const MODEL_LABELS: Record<SetupModel, string> = {
  story: '文章のモデル',
  image: '絵のモデル',
}

export type SetupStep = {
  id: StepId
  label: string
  status: StepStatus
  /** 0-100 while the step reports a percent, otherwise null. */
  percent: number | null
  message: string
}

export type SetupState = {
  steps: SetupStep[]
  warnings: string[]
  /** Why the setup stopped, shown with a button to try again. */
  error: string | null
  logFile: string | null
  finished: boolean
}

export type GpuInfo = {
  vendor: 'nvidia' | 'apple' | 'none'
  name: string | null
  vramGb: number | null
}

export type MachineInfo = {
  platform: NodeJS.Platform
  arch: string
  memoryGb: number
  freeDiskGb: number
  gpu: GpuInfo
}

export type CheckResult = {
  errors: string[]
  warnings: string[]
}

function gb(value: number): string {
  return value.toFixed(1)
}

export type CheckOptions = {
  /**
   * True when an earlier run passed this check and went on (userData/venv/ exists).
   * What it installed uses up the free space, so too little space only warns then.
   */
  resumed?: boolean
}

export function checkMachine(info: MachineInfo, options: CheckOptions = {}): CheckResult {
  const errors: string[] = []
  const warnings: string[] = []
  if (info.freeDiskGb < MIN_FREE_DISK_GB) {
    if (options.resumed === true) {
      warnings.push(`空き容量が ${gb(info.freeDiskGb)}GB です。足りなくなると、ダウンロードが途中で止まります。`)
    } else {
      errors.push(
        `空き容量が足りません。いまの空き容量は ${gb(info.freeDiskGb)}GB で、${MIN_FREE_DISK_GB}GB 以上が必要です。`,
      )
    }
  }
  if (info.memoryGb < MIN_MEMORY_GB) {
    warnings.push(
      `メモリが ${gb(info.memoryGb)}GB で、${MIN_MEMORY_GB}GB より少ないです。生成が遅くなったり、途中で止まったりすることがあります。`,
    )
  }
  if (info.gpu.vendor === 'none') {
    warnings.push('使える GPU が見つかりませんでした。CPU で動かすので、生成にとても時間がかかります。')
  }
  return { errors, warnings }
}

export function describeMachine(info: MachineInfo): string {
  const gpu =
    info.gpu.vendor === 'none'
      ? 'GPU なし'
      : `${info.gpu.name ?? info.gpu.vendor}${info.gpu.vramGb === null ? '' : `（${gb(info.gpu.vramGb)}GB）`}`
  return `${info.platform} ${info.arch}、メモリ ${gb(info.memoryGb)}GB、空き容量 ${gb(info.freeDiskGb)}GB、${gpu}`
}

/** The first GPU in the output of `nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits`. */
export function parseNvidiaSmi(output: string): GpuInfo | null {
  const line = output
    .split(/\r?\n/)
    .map((l) => l.trim())
    .find((l) => l !== '')
  if (line === undefined) {
    return null
  }
  const separator = line.lastIndexOf(',')
  if (separator === -1) {
    return null
  }
  const name = line.slice(0, separator).trim()
  const mib = Number(line.slice(separator + 1).trim())
  if (name === '' || !Number.isFinite(mib)) {
    return null
  }
  return { vendor: 'nvidia', name, vramGb: mib / 1024 }
}

/** stdout of a command, or null when it cannot be run or fails. */
export type CommandOutput = (command: string, args: string[]) => Promise<string | null>

const commandOutput: CommandOutput = (command, args) =>
  new Promise((resolve) => {
    const child = spawn(command, args, { stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true })
    let out = ''
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk: string) => {
      out += chunk
    })
    child.once('error', () => resolve(null))
    child.once('close', (code) => resolve(code === 0 ? out : null))
  })

export async function detectGpu(
  os: { platform: NodeJS.Platform; arch: string; memoryGb: number },
  run: CommandOutput = commandOutput,
): Promise<GpuInfo> {
  if (os.platform === 'darwin') {
    // Apple silicon shares the memory with the GPU (MPS). Intel Macs run on the CPU.
    return os.arch === 'arm64'
      ? { vendor: 'apple', name: 'Apple Silicon', vramGb: os.memoryGb }
      : { vendor: 'none', name: null, vramGb: null }
  }
  const output = await run('nvidia-smi', NVIDIA_SMI_ARGS)
  return (output === null ? null : parseNvidiaSmi(output)) ?? { vendor: 'none', name: null, vramGb: null }
}

/** The computer, with the free space of the disk that holds `dir`. */
export async function detectMachine(dir: string, run: CommandOutput = commandOutput): Promise<MachineInfo> {
  await mkdir(dir, { recursive: true })
  const disk = await statfs(dir)
  const os = { platform: platform(), arch: arch(), memoryGb: totalmem() / GIB }
  return {
    ...os,
    freeDiskGb: (disk.bavail * disk.bsize) / GIB,
    gpu: await detectGpu(os, run),
  }
}

export type TorchVariant = 'cuda' | 'default'

/** The CUDA build of PyTorch on Windows with an NVIDIA GPU, the standard build otherwise. */
export function torchVariant(info: MachineInfo): TorchVariant {
  return info.platform === 'win32' && info.gpu.vendor === 'nvidia' ? 'cuda' : 'default'
}

export type SetupPaths = {
  userData: string
  /** Folder with backend/pyproject.toml and uv.lock. */
  backendDir: string
  uv: string
  /** File that receives the output of the setup's commands. */
  logFile: string
}

export function venvDir(userData: string): string {
  return join(userData, 'venv')
}

export function dataDir(userData: string): string {
  return join(userData, 'data')
}

export function venvPython(userData: string, os: NodeJS.Platform = process.platform): string {
  return os === 'win32' ? join(venvDir(userData), 'Scripts', 'python.exe') : join(venvDir(userData), 'bin', 'python')
}

/**
 * Environment for uv: the Python environment and the Python that uv installs live in userData.
 * The .pyc files go there too; written next to the backend's source, they would change the
 * packaged app's files, which no longer match its signature.
 */
export function uvEnv(userData: string, base: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  return {
    ...base,
    UV_PROJECT_ENVIRONMENT: venvDir(userData),
    UV_PYTHON_INSTALL_DIR: join(userData, 'python'),
    UV_MANAGED_PYTHON: '1',
    PYTHONPYCACHEPREFIX: join(userData, 'pycache'),
  }
}

/**
 * Environment for `uv run python -m ehon serve`. The environment is not synced again,
 * which would put the standard PyTorch back over the CUDA build.
 */
export function serverEnv(userData: string, base: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  return { ...uvEnv(userData, base), UV_NO_SYNC: '1', EHON_DATA_DIR: dataDir(userData) }
}

export function lockedTorchVersion(lock: string): string {
  const match = /\[\[package\]\]\r?\nname = "torch"\r?\nversion = "([^"]+)"/.exec(lock)
  if (match?.[1] === undefined) {
    throw new Error('torch is not in uv.lock')
  }
  return match[1]
}

export type Command = { command: string; args: string[] }

export function pythonCommands(
  paths: SetupPaths,
  variant: TorchVariant,
  torchVersion: string,
  os: NodeJS.Platform = process.platform,
): Command[] {
  const commands: Command[] = [{ command: paths.uv, args: ['sync', '--frozen', '--no-dev', '--group', 'models'] }]
  if (variant === 'cuda') {
    // uv picks the CUDA build that matches the installed NVIDIA driver.
    commands.push({
      command: paths.uv,
      args: [
        'pip',
        'install',
        '--python',
        venvPython(paths.userData, os),
        '--torch-backend',
        'auto',
        '--reinstall-package',
        'torch',
        `torch==${torchVersion}`,
      ],
    })
  }
  return commands
}

type VenvMarker = { lock_sha256: string; torch: TorchVariant }

function sha256(text: string): string {
  return createHash('sha256').update(text).digest('hex')
}

async function readJson(file: string): Promise<unknown> {
  try {
    return JSON.parse(await readFile(file, 'utf8')) as unknown
  } catch {
    return null
  }
}

/** True when the environment was made from the current uv.lock with the same PyTorch. */
export async function isPythonReady(paths: SetupPaths, variant: TorchVariant): Promise<boolean> {
  const marker = (await readJson(join(venvDir(paths.userData), VENV_MARKER_FILE))) as Partial<VenvMarker> | null
  if (marker === null) {
    return false
  }
  const lock = await readFile(join(paths.backendDir, 'uv.lock'), 'utf8')
  return marker.lock_sha256 === sha256(lock) && marker.torch === variant
}

async function writeVenvMarker(paths: SetupPaths, variant: TorchVariant, lock: string): Promise<void> {
  const marker: VenvMarker = { lock_sha256: sha256(lock), torch: variant }
  await writeFile(join(venvDir(paths.userData), VENV_MARKER_FILE), `${JSON.stringify(marker, null, 2)}\n`)
}

export type RunCommandOptions = {
  cwd: string
  env: NodeJS.ProcessEnv
  log: WriteStream
  signal?: AbortSignal
  onLine?: (line: string) => void
}

export type RunCommand = (command: Command, options: RunCommandOptions) => Promise<void>

export const runCommand: RunCommand = ({ command, args }, options) =>
  new Promise((resolve, reject) => {
    options.signal?.throwIfAborted()
    options.log.write(`[${new Date().toISOString()}] ${command} ${args.join(' ')} (cwd: ${options.cwd})\n`)
    const child = spawn(command, args, {
      cwd: options.cwd,
      env: options.env,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })
    const onAbort = (): void => {
      child.kill()
    }
    options.signal?.addEventListener('abort', onAbort, { once: true })
    for (const stream of [child.stdout, child.stderr]) {
      let pending = ''
      stream.setEncoding('utf8')
      stream.on('data', (chunk: string) => {
        options.log.write(chunk)
        const lines = (pending + chunk).split(/\r?\n|\r/)
        pending = lines.pop() ?? ''
        for (const line of lines) {
          if (line.trim() !== '') options.onLine?.(line.trim())
        }
      })
    }
    child.once('error', (error) => {
      options.signal?.removeEventListener('abort', onAbort)
      reject(error)
    })
    child.once('close', (code, signal) => {
      options.signal?.removeEventListener('abort', onAbort)
      if (options.signal?.aborted) {
        reject(options.signal.reason)
      } else if (code === 0) {
        resolve()
      } else {
        reject(new Error(`${command} ${args[0] ?? ''} failed (code: ${code}, signal: ${signal})`))
      }
    })
  })

type ModelState = { name: string; downloaded: boolean }

export async function missingModels(apiBase: string, fetchFn: typeof fetch = fetch): Promise<SetupModel[]> {
  const response = await fetchFn(`${apiBase}/system`)
  if (!response.ok) {
    throw new Error(`GET /system failed: ${response.status}`)
  }
  const body = (await response.json()) as { models: ModelState[] }
  const downloaded = new Set(body.models.filter((m) => m.downloaded).map((m) => m.name))
  return SETUP_MODELS.filter((name) => !downloaded.has(name))
}

type JobEvent = { stage: string; label: string; stage_percent: number; message?: string }

/** Split Server-Sent Events text into the parsed `data:` of each complete event and the rest. */
export function parseSseEvents(text: string): { events: unknown[]; rest: string } {
  const blocks = text.split(/\r?\n\r?\n/)
  const rest = blocks.pop() ?? ''
  const events: unknown[] = []
  for (const block of blocks) {
    const data = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n')
    if (data !== '') {
      events.push(JSON.parse(data))
    }
  }
  return { events, rest }
}

/**
 * Download one model through the server (POST /models/download) and report its percent.
 * Files the server has already downloaded are kept, so an interrupted download continues.
 */
export async function downloadModel(
  apiBase: string,
  name: string,
  onPercent: (percent: number) => void,
  options: { fetch?: typeof fetch; signal?: AbortSignal } = {},
): Promise<void> {
  const fetchFn = options.fetch ?? fetch
  const started = await fetchFn(`${apiBase}/models/download`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
    signal: options.signal,
  })
  if (started.status !== 202) {
    throw new Error(`POST /models/download failed: ${started.status}`)
  }
  const { job_id: jobId } = (await started.json()) as { job_id: string }
  const response = await fetchFn(`${apiBase}/jobs/${encodeURIComponent(jobId)}/events`, {
    signal: options.signal,
  })
  if (!response.ok || response.body === null) {
    throw new Error(`GET /jobs/${jobId}/events failed: ${response.status}`)
  }
  const decoder = new TextDecoder()
  let text = ''
  for await (const chunk of response.body) {
    text += decoder.decode(chunk, { stream: true })
    const parsed = parseSseEvents(text)
    text = parsed.rest
    for (const event of parsed.events as JobEvent[]) {
      if (event.stage === 'download') {
        onPercent(event.stage_percent)
      } else if (event.stage === 'done') {
        onPercent(100)
        return
      } else if (event.stage === 'failed') {
        throw new Error(event.message || event.label)
      }
    }
  }
  throw new Error(`The events of job ${jobId} ended before it finished`)
}

export async function isSetupDone(userData: string): Promise<boolean> {
  return (await readJson(join(userData, SETUP_DONE_FILE))) !== null
}

/**
 * True when the setup page has to be shown: setup_done.json is missing, or the Python
 * environment is missing or was made from another uv.lock (for example after an update).
 */
export async function needsSetup(paths: SetupPaths): Promise<boolean> {
  const done = (await readJson(join(paths.userData, SETUP_DONE_FILE))) as { torch?: unknown } | null
  if (done === null || (done.torch !== 'cuda' && done.torch !== 'default')) {
    return true
  }
  return !(await isPythonReady(paths, done.torch))
}

async function isDirectory(path: string): Promise<boolean> {
  try {
    return (await stat(path)).isDirectory()
  } catch {
    return false
  }
}

export async function writeSetupDone(userData: string, variant: TorchVariant, now: Date = new Date()): Promise<void> {
  const body = { finished_at: now.toISOString(), torch: variant }
  await writeFile(join(userData, SETUP_DONE_FILE), `${JSON.stringify(body, null, 2)}\n`)
}

/** An error whose message is shown on the setup page as it is. */
export class SetupError extends Error {}

export type StepContext = {
  update: (progress: { percent?: number | null; message?: string }) => void
  setWarnings: (warnings: string[]) => void
  signal: AbortSignal
}

export type StepDefinition = {
  id: StepId
  run: (context: StepContext) => Promise<void>
}

/**
 * Runs the steps in order. When a step fails, the setup stops there; run() again
 * starts from the failed step, and the steps already done are not run again.
 */
export class SetupRunner {
  private readonly definitions: StepDefinition[]
  private readonly onChange: (state: SetupState) => void
  private current: SetupState
  private running: Promise<boolean> | null = null

  constructor(
    definitions: StepDefinition[],
    options: { logFile?: string; onChange?: (state: SetupState) => void } = {},
  ) {
    this.definitions = definitions
    this.onChange = options.onChange ?? (() => undefined)
    this.current = {
      steps: definitions.map((d) => ({
        id: d.id,
        label: STEP_LABELS[d.id],
        status: 'pending',
        percent: null,
        message: '',
      })),
      warnings: [],
      error: null,
      logFile: options.logFile ?? null,
      finished: false,
    }
  }

  get state(): SetupState {
    return structuredClone(this.current)
  }

  /** True when every step is done. Calls made while running share the same run. */
  run(signal: AbortSignal = new AbortController().signal): Promise<boolean> {
    this.running ??= this.runSteps(signal).finally(() => {
      this.running = null
    })
    return this.running
  }

  private emit(): void {
    this.onChange(this.state)
  }

  private async runSteps(signal: AbortSignal): Promise<boolean> {
    this.current.error = null
    for (const [index, definition] of this.definitions.entries()) {
      const step = this.current.steps[index]
      if (step === undefined || step.status === 'done') {
        continue
      }
      Object.assign(step, { status: 'running', percent: null, message: '' })
      this.emit()
      const context: StepContext = {
        update: (progress) => {
          if (progress.percent !== undefined) step.percent = progress.percent
          if (progress.message !== undefined) step.message = progress.message
          this.emit()
        },
        setWarnings: (warnings) => {
          this.current.warnings = [...warnings]
          this.emit()
        },
        signal,
      }
      try {
        signal.throwIfAborted()
        await definition.run(context)
      } catch (error) {
        step.status = 'failed'
        this.current.error =
          error instanceof SetupError
            ? error.message
            : `${step.label}で止まりました。${error instanceof Error ? error.message : String(error)}`
        this.emit()
        return false
      }
      step.status = 'done'
      this.emit()
    }
    this.current.finished = true
    this.emit()
    return true
  }
}

export type SetupDeps = {
  paths: SetupPaths
  startServer: (env: NodeJS.ProcessEnv, signal: AbortSignal) => Promise<ServerHandle>
  detectMachine?: (dir: string) => Promise<MachineInfo>
  runCommand?: RunCommand
  fetch?: typeof fetch
  env?: NodeJS.ProcessEnv
}

/** The setup's steps and the server that the models step starts. */
export class FirstRunSetup {
  /** Running after the models step; the app keeps using it. */
  server: ServerHandle | null = null
  readonly runner: SetupRunner
  private readonly deps: SetupDeps
  private variant: TorchVariant = 'default'

  constructor(deps: SetupDeps, onChange?: (state: SetupState) => void) {
    this.deps = deps
    this.runner = new SetupRunner(
      [
        { id: 'check', run: (c) => this.check(c) },
        { id: 'python', run: (c) => this.python(c) },
        { id: 'models', run: (c) => this.models(c) },
        { id: 'launch', run: (c) => this.launch(c) },
      ],
      { logFile: deps.paths.logFile, onChange },
    )
  }

  private async check(context: StepContext): Promise<void> {
    const detect = this.deps.detectMachine ?? ((dir: string) => detectMachine(dir))
    const info = await detect(this.deps.paths.userData)
    const resumed = await isDirectory(venvDir(this.deps.paths.userData))
    const { errors, warnings } = checkMachine(info, { resumed })
    context.setWarnings(warnings)
    context.update({ message: describeMachine(info) })
    if (errors.length > 0) {
      throw new SetupError(errors.join('\n'))
    }
    this.variant = torchVariant(info)
  }

  private async python(context: StepContext): Promise<void> {
    const { paths } = this.deps
    if (await isPythonReady(paths, this.variant)) {
      context.update({ message: 'できています' })
      return
    }
    const lock = await readFile(join(paths.backendDir, 'uv.lock'), 'utf8')
    const run = this.deps.runCommand ?? runCommand
    const env = uvEnv(paths.userData, this.deps.env)
    await mkdir(dirname(paths.logFile), { recursive: true })
    const log = createWriteStream(paths.logFile, { flags: 'a' })
    log.on('error', (error) => {
      console.error(`Could not write the setup log: ${error.message}`)
    })
    try {
      for (const command of pythonCommands(paths, this.variant, lockedTorchVersion(lock))) {
        await run(command, {
          cwd: paths.backendDir,
          env,
          log,
          signal: context.signal,
          onLine: (line) => context.update({ message: line }),
        })
      }
    } finally {
      log.end()
    }
    await writeVenvMarker(paths, this.variant, lock)
    context.update({ message: 'できました' })
  }

  private async ensureServer(signal: AbortSignal): Promise<ServerHandle> {
    const running = this.server
    if (running !== null && running.child.exitCode === null && running.child.signalCode === null) {
      return running
    }
    this.server = await this.deps.startServer(serverEnv(this.deps.paths.userData, this.deps.env), signal)
    return this.server
  }

  private async models(context: StepContext): Promise<void> {
    context.update({ message: '生成サーバーを起動しています' })
    const server = await this.ensureServer(context.signal)
    const missing = await missingModels(server.apiBase, this.deps.fetch)
    for (const [index, name] of missing.entries()) {
      const label = `${MODEL_LABELS[name]}（${index + 1}/${missing.length}）`
      context.update({ percent: 0, message: label })
      await downloadModel(server.apiBase, name, (percent) => context.update({ percent, message: label }), {
        fetch: this.deps.fetch,
        signal: context.signal,
      })
    }
    context.update({ percent: null, message: 'できました' })
  }

  private async launch(context: StepContext): Promise<void> {
    await this.ensureServer(context.signal)
    await writeSetupDone(this.deps.paths.userData, this.variant)
  }
}
