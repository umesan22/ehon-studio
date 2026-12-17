import { cpSync, existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { extname, join, resolve, sep } from 'node:path'
import react from '@vitejs/plugin-react'
import { loadEnv, type Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

const SAMPLES_DIR = resolve(import.meta.dirname, '../samples')
const PAGE_JSON = /^page_\d{3,}\.json$/
const PAGE_FILES = ['image', 'image_with_text', 'audio'] as const
const CONTENT_TYPES: Record<string, string> = {
  '.json': 'application/json',
  '.png': 'image/png',
  '.wav': 'audio/wav',
}

type SamplePage = Record<string, unknown>

// A sample is published as it is, so a page that is not finished stops the build.
// Pages made with the fake models only warn: they are used to try the build locally.
function checkSample(id: string, folder: string, pages: SamplePage[], warn: (message: string) => void): void {
  if (pages.length === 0) {
    throw new Error(`Sample ${id}: it has no page`)
  }
  const fake: unknown[] = []
  for (const page of pages) {
    const where = `Sample ${id} page ${String(page.index)}`
    if (page.status !== 'done') {
      throw new Error(`${where}: status is ${JSON.stringify(page.status)}, not "done"`)
    }
    for (const key of PAGE_FILES) {
      const name = page[key]
      if (name === null || name === undefined) continue
      const path = join(folder, String(name))
      if (!existsSync(path) || !statSync(path).isFile()) {
        throw new Error(`${where}: ${key} ${String(name)} does not exist in samples/${id}/`)
      }
    }
    if (page.narration === true && (page.audio === null || page.audio === undefined)) {
      throw new Error(`${where}: narration is on but it has no audio`)
    }
    if (page.tts_engine === 'fake') fake.push(page.index)
  }
  if (fake.length > 0) {
    warn(`Sample ${id} pages ${fake.join(', ')} were made with the fake models (tts_engine "fake")`)
  }
}

// The books in samples/<id>/ as the API gives them: book.json with its pages.
function readSamples(warn: (message: string) => void): Record<string, unknown>[] {
  if (!existsSync(SAMPLES_DIR)) return []
  return readdirSync(SAMPLES_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(SAMPLES_DIR, entry.name, 'book.json')))
    .map((entry) => {
      const folder = join(SAMPLES_DIR, entry.name)
      const read = (name: string): Record<string, unknown> =>
        JSON.parse(readFileSync(join(folder, name), 'utf-8')) as Record<string, unknown>
      const pages = readdirSync(folder)
        .filter((name) => PAGE_JSON.test(name))
        .sort()
        .map(read)
      checkSample(entry.name, folder, pages, warn)
      return { ...read('book.json'), pages } as Record<string, unknown>
    })
    .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)))
}

// VITE_STATIC_SAMPLES=1: the page reads samples/ instead of the API (src/api/samples.ts).
// The build puts samples/<id>/ next to the page and writes their list to samples/index.json.
function staticSamples(): Plugin {
  let outDir = ''
  return {
    name: 'ehon-static-samples',
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir)
    },
    configureServer(server) {
      server.middlewares.use('/samples/', (req, res, next) => {
        const name = decodeURIComponent((req.url ?? '').split('?')[0]).replace(/^\/+/, '')
        if (name === 'index.json') {
          let body: string
          try {
            body = JSON.stringify(readSamples((message) => server.config.logger.warn(message)))
          } catch (error) {
            // The dev server keeps running: the page shows that the samples cannot be read.
            res.statusCode = 500
            res.setHeader('Content-Type', 'text/plain; charset=utf-8')
            res.end(error instanceof Error ? error.message : String(error))
            return
          }
          res.setHeader('Content-Type', 'application/json')
          res.end(body)
          return
        }
        const path = resolve(SAMPLES_DIR, name)
        if (!path.startsWith(SAMPLES_DIR + sep) || !existsSync(path) || !statSync(path).isFile()) {
          next()
          return
        }
        const type = CONTENT_TYPES[extname(path).toLowerCase()]
        if (type) res.setHeader('Content-Type', type)
        res.end(readFileSync(path))
      })
    },
    generateBundle() {
      const samples = readSamples((message) => this.warn(message))
      this.emitFile({ type: 'asset', fileName: 'samples/index.json', source: JSON.stringify(samples) })
    },
    writeBundle() {
      if (existsSync(SAMPLES_DIR)) cpSync(SAMPLES_DIR, join(outDir, 'samples'), { recursive: true })
    },
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const staticMode = loadEnv(mode, process.cwd(), 'VITE_').VITE_STATIC_SAMPLES === '1'
  return {
    plugins: [react(), ...(staticMode ? [staticSamples()] : [])],
    // GitHub Pages serves the page under /<repository>/: relative addresses work at any path.
    base: staticMode ? './' : '/',
    // `@/` is src/, as in tsconfig.app.json. Vitest and Storybook read this file too.
    resolve: { alias: { '@': resolve(import.meta.dirname, 'src') } },
    build: {
      // The licenses of the dependencies in the bundle. The desktop app puts this file in
      // Resources/licenses/ (desktop/electron-builder.yml, docs/licenses.md).
      license: { fileName: '.vite/frontend-licenses.txt' },
    },
    test: {
      environment: 'jsdom',
    },
  }
})
