#!/usr/bin/env node
// Checks that the license files the desktop app ships (docs/licenses.md) are there.
// Run before electron-builder (`npm run dist` in desktop/), which only warns when a file
// in extraResources is missing and would make a dmg / exe without it.
//
//   node scripts/check_licenses.mjs
//
// frontend-licenses.txt is made by the frontend's build (cd frontend && npm run build).
import { existsSync, statSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), '..')

// The files that desktop/electron-builder.yml puts in Resources/licenses/.
export const LICENSE_FILES = [
  'LICENSE',
  join('desktop', 'licenses', 'LGPL-2.1.txt'),
  join('desktop', 'licenses', 'uv-LICENSE-MIT.txt'),
  join('desktop', 'licenses', 'THIRD_PARTY_NOTICES.md'),
  join('frontend', 'dist', '.vite', 'frontend-licenses.txt'),
]

export function missingFiles(root = repoRoot, files = LICENSE_FILES) {
  return files.filter((file) => {
    const path = join(root, file)
    return !existsSync(path) || !statSync(path).isFile() || statSync(path).size === 0
  })
}

function main() {
  const missing = missingFiles()
  if (missing.length > 0) {
    console.error('These license files are missing or empty:')
    for (const file of missing) {
      console.error(`  ${relative(process.cwd(), join(repoRoot, file))}`)
    }
    console.error('frontend-licenses.txt is made by: cd frontend && npm run build')
    process.exit(1)
  }
  console.log(`License files: all ${LICENSE_FILES.length} are there`)
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main()
}
