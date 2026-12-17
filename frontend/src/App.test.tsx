import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import App from '@/App'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  delete window.ehon
})

describe('App', () => {
  it('shows connected when /health succeeds', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }))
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

  it('opens the books from the menu', async () => {
    const book = {
      id: 'aaaa0001',
      title: 'こぎつねの ぼうけん',
      request_text: 'キツネの絵本',
      age_range: '3-5',
      art_style: 'watercolor',
      page_count: 5,
      cover: null,
      status: 'done',
      created_at: '2026-12-16T12:00:00Z',
    }
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith('/books')
        ? new Response(JSON.stringify([book]), { status: 200 })
        : new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    )

    const menu = screen.getByRole('navigation', { name: 'メニュー' })
    expect(
      within(menu)
        .getAllByRole('link')
        .map((link) => link.textContent),
    ).toEqual(['新しい絵本', '作った絵本', '読み方辞書'])
    fireEvent.click(within(menu).getByRole('link', { name: '作った絵本' }))

    expect(await screen.findByRole('heading', { name: '作った絵本' })).toBeDefined()
    expect(await screen.findByRole('link', { name: /こぎつねの ぼうけん/ })).toBeDefined()
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/books`)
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

  it('shows only the samples with VITE_STATIC_SAMPLES=1', async () => {
    vi.stubEnv('VITE_STATIC_SAMPLES', '1')
    vi.resetModules()
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response('[]', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const { default: StaticApp } = await import('@/App')

    render(
      <MemoryRouter>
        <StaticApp />
      </MemoryRouter>,
    )

    expect(screen.getByText('これは生成済みのサンプルです')).toBeDefined()
    expect(await screen.findByText('サンプルの絵本はまだありません')).toBeDefined()
    expect(screen.queryByRole('link', { name: '新しい絵本' })).toBeNull()
    expect(screen.queryByRole('link', { name: '読み方辞書' })).toBeNull()
    expect(screen.queryByText('サーバーに接続しました')).toBeNull()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledWith('samples/index.json')
  })
})
