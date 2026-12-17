import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => {
  delete window.ehon
  vi.resetModules()
})

describe('API_BASE', () => {
  it('uses window.ehon.apiBase from the desktop app first', async () => {
    window.ehon = { apiBase: 'http://127.0.0.1:54321' }
    vi.resetModules()
    const { API_BASE } = await import('@/api/client')
    expect(API_BASE).toBe('http://127.0.0.1:54321')
  })

  it('falls back to VITE_API_BASE or the dev server port', async () => {
    vi.resetModules()
    const { API_BASE } = await import('@/api/client')
    expect(API_BASE).toBe(import.meta.env.VITE_API_BASE ?? 'http://localhost:8765')
  })
})
