import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { API_BASE } from './api/client'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  delete window.ehon
})

describe('App', () => {
  it('shows connected when /health succeeds', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: 'えほんスタジオ' })).toBeDefined()
    expect(await screen.findByText('サーバーに接続しました')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/health`)
  })

  it('shows unreachable when /health fails', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Failed to fetch')))

    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    )

    expect(await screen.findByText('サーバーに接続できません')).toBeDefined()
  })

  it('opens the dictionary from the menu', async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith('/dictionary')
        ? new Response(JSON.stringify([{ surface: '子狐', kana: 'こぎつね', note: '' }]), { status: 200 })
        : new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('link', { name: '読み方辞書' }))

    expect(await screen.findByRole('heading', { name: '読み方辞書' })).toBeDefined()
    expect(await screen.findByText('こぎつね')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/dictionary`)
  })

  it('shows the setup page while the desktop app sets up', async () => {
    const fetchMock = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', fetchMock)
    window.ehon = {
      apiBase: null,
      setup: { getState: async () => null, onState: () => () => undefined, retry: () => undefined },
    }

    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: 'えほんスタジオの準備' })).toBeDefined()
    expect(screen.queryByRole('navigation', { name: 'メニュー' })).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
