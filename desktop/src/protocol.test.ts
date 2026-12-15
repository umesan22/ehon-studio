import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { APP_URL, resolveAppFile } from './protocol'

describe('resolveAppFile', () => {
  let work: string
  let dist: string

  beforeAll(async () => {
    work = await mkdtemp(join(tmpdir(), 'ehon-protocol-'))
    dist = join(work, 'dist')
    await mkdir(join(dist, 'assets'), { recursive: true })
    await writeFile(join(dist, 'index.html'), '<!doctype html>')
    await writeFile(join(dist, 'assets', 'index-abc.js'), '')
    await writeFile(join(work, 'secret.txt'), '')
  })

  afterAll(async () => {
    await rm(work, { recursive: true, force: true })
  })

  it('serves index.html at the top', () => {
    expect(APP_URL).toBe('app://ehon/')
    expect(resolveAppFile(dist, APP_URL)).toBe(join(dist, 'index.html'))
  })

  it('serves the files of the build', () => {
    expect(resolveAppFile(dist, 'app://ehon/assets/index-abc.js')).toBe(join(dist, 'assets', 'index-abc.js'))
  })

  it('serves index.html for the pages of the router', () => {
    expect(resolveAppFile(dist, 'app://ehon/books/abc123')).toBe(join(dist, 'index.html'))
    expect(resolveAppFile(dist, 'app://ehon/dictionary?word=x')).toBe(join(dist, 'index.html'))
  })

  it('returns null for a missing file', () => {
    expect(resolveAppFile(dist, 'app://ehon/assets/missing.js')).toBeNull()
  })

  it('does not serve files outside the build', () => {
    expect(resolveAppFile(dist, 'app://ehon/../secret.txt')).toBeNull()
    expect(resolveAppFile(dist, 'app://ehon/%2e%2e/secret.txt')).toBeNull()
    expect(resolveAppFile(dist, 'app://ehon/assets/..%2f..%2fsecret.txt')).toBeNull()
  })

  it('returns null for another host or scheme', () => {
    expect(resolveAppFile(dist, 'app://other/index.html')).toBeNull()
    expect(resolveAppFile(dist, 'file:///index.html')).toBeNull()
    expect(resolveAppFile(dist, 'not a url')).toBeNull()
  })
})
