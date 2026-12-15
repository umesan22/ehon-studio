// The packaged app shows frontend/dist at app://ehon/ instead of a file:// URL.
// With file://, the absolute /assets/... paths of the Vite build do not load, BrowserRouter
// sees the file's path instead of "/", and the page's origin is "null", which the server's
// CORS does not allow (backend/ehon/api/app.py allows app://ehon).
import { existsSync, statSync } from 'node:fs'
import { extname, isAbsolute, join, relative, resolve } from 'node:path'

export const APP_SCHEME = 'app'
export const APP_HOST = 'ehon'
export const APP_URL = `${APP_SCHEME}://${APP_HOST}/`

function isFile(path: string): boolean {
  return existsSync(path) && statSync(path).isFile()
}

/**
 * The file in `distDir` that answers `url`, or null when there is none.
 * A path without an extension is a page of the router and gets index.html.
 */
export function resolveAppFile(distDir: string, url: string): string | null {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return null
  }
  if (parsed.protocol !== `${APP_SCHEME}:` || parsed.host !== APP_HOST) {
    return null
  }
  let pathname: string
  try {
    pathname = decodeURIComponent(parsed.pathname)
  } catch {
    return null
  }
  const root = resolve(distDir)
  const file = resolve(join(root, pathname))
  const inside = relative(root, file)
  // isAbsolute: another drive on Windows.
  if (inside.startsWith('..') || isAbsolute(inside)) {
    return null
  }
  if (isFile(file)) {
    return file
  }
  if (extname(pathname) === '') {
    const index = join(root, 'index.html')
    return isFile(index) ? index : null
  }
  return null
}
