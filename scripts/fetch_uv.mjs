#!/usr/bin/env node
// Downloads the uv executable that the desktop app bundles, at a fixed version.
// The app uses it on first run to make the Python environment (desktop/src/setup.ts).
//
//   node scripts/fetch_uv.mjs [--target <rust target triple>]
//
// The executable is written to desktop/resources/uv/ (uv, or uv.exe on Windows),
// with a VERSION file. Nothing is downloaded when that version is already there.
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { chmod, copyFile, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

// When raising the version, fetch desktop/licenses/uv-LICENSE-MIT.txt again from
// LICENSE-MIT at the tag of the new version.
export const UV_VERSION = '0.13.13'

// SHA-256 of each archive, from the .sha256 files of the GitHub release.
export const UV_ARCHIVES = {
  'aarch64-apple-darwin': {
    file: 'uv-aarch64-apple-darwin.tar.gz',
    sha256: '9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5',
  },
  'x86_64-apple-darwin': {
    file: 'uv-x86_64-apple-darwin.tar.gz',
    sha256: '3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5',
  },
  'x86_64-pc-windows-msvc': {
    file: 'uv-x86_64-pc-windows-msvc.zip',
    sha256: 'b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a',
  },
  'x86_64-unknown-linux-gnu': {
    file: 'uv-x86_64-unknown-linux-gnu.tar.gz',
    sha256: 'f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9',
  },
}

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), '..')
export const OUT_DIR = join(repoRoot, 'desktop', 'resources', 'uv')

export function targetFor(platform, arch) {
  const targets = {
    'darwin-arm64': 'aarch64-apple-darwin',
    'darwin-x64': 'x86_64-apple-darwin',
    'win32-x64': 'x86_64-pc-windows-msvc',
    'linux-x64': 'x86_64-unknown-linux-gnu',
  }
  const target = targets[`${platform}-${arch}`]
  if (target === undefined) {
    throw new Error(`No uv build for ${platform}-${arch}`)
  }
  return target
}

function parseTarget(argv) {
  const index = argv.indexOf('--target')
  if (index === -1) {
    return targetFor(process.platform, process.arch)
  }
  const target = argv[index + 1]
  if (target === undefined || !(target in UV_ARCHIVES)) {
    throw new Error(`--target must be one of: ${Object.keys(UV_ARCHIVES).join(', ')}`)
  }
  return target
}

async function readVersion(file) {
  try {
    return (await readFile(file, 'utf8')).trim()
  } catch {
    return null
  }
}

async function main() {
  const target = parseTarget(process.argv.slice(2))
  const { file, sha256 } = UV_ARCHIVES[target]
  const exe = target.includes('windows') ? 'uv.exe' : 'uv'
  const versionFile = join(OUT_DIR, 'VERSION')
  const stamp = `${UV_VERSION} ${target}`

  if ((await readVersion(versionFile)) === stamp) {
    console.log(`uv ${UV_VERSION} (${target}) is already in ${OUT_DIR}`)
    return
  }

  const url = `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/${file}`
  console.log(`Downloading ${url}`)
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`GET ${url} failed: ${response.status}`)
  }
  const archive = Buffer.from(await response.arrayBuffer())
  const actual = createHash('sha256').update(archive).digest('hex')
  if (actual !== sha256) {
    throw new Error(`SHA-256 of ${file} is ${actual}, expected ${sha256}`)
  }

  const work = await mkdtemp(join(tmpdir(), 'ehon-uv-'))
  try {
    const archivePath = join(work, file)
    await writeFile(archivePath, archive)
    // tar reads both .tar.gz and .zip (bsdtar on macOS and Windows 10+).
    const result = spawnSync('tar', ['-xf', archivePath, '-C', work], { stdio: 'inherit' })
    if (result.status !== 0) {
      throw new Error(`tar failed with status ${result.status}`)
    }
    // The .tar.gz has a folder named after the archive; the .zip has the files at the top.
    const folder = file.replace(/\.(tar\.gz|zip)$/, '')
    const extracted = target.includes('windows') ? join(work, exe) : join(work, folder, exe)

    await rm(OUT_DIR, { recursive: true, force: true })
    await mkdir(OUT_DIR, { recursive: true })
    await copyFile(extracted, join(OUT_DIR, exe))
    await chmod(join(OUT_DIR, exe), 0o755)
    await writeFile(versionFile, `${stamp}\n`)
  } finally {
    await rm(work, { recursive: true, force: true })
  }
  console.log(`uv ${UV_VERSION} (${target}) is in ${OUT_DIR}`)
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error instanceof Error ? error.message : error)
    process.exit(1)
  })
}
