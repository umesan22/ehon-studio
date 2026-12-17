import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import DictionaryPage from '@/pages/DictionaryPage/DictionaryPage'
import type { DictionaryEntry } from '@/types'

const DICTIONARY_URL = `${API_BASE}/dictionary`

const ENTRIES: DictionaryEntry[] = [
  { surface: '子狐', kana: 'こぎつね', note: '' },
  { surface: '森', kana: 'もり', note: '' },
]

type Call = { method: string; url: string; body: unknown }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function fakeServer(entries: DictionaryEntry[] = ENTRIES): Call[] {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(async (input, init) => {
      const method = init?.method ?? 'GET'
      const body: unknown = init?.body ? JSON.parse(init.body as string) : null
      calls.push({ method, url: String(input), body })
      return json(method === 'PUT' ? body : entries)
    }),
  )
  return calls
}

async function list(): Promise<HTMLElement> {
  return screen.findByRole('list', { name: '登録したことば' })
}

function addForm(): HTMLElement {
  return screen.getByRole('form', { name: 'ことばを追加' })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('DictionaryPage', () => {
  it('loads the app dictionary', async () => {
    const calls = fakeServer()
    render(<DictionaryPage />)

    expect(screen.getByText('読み込んでいます')).toBeDefined()
    expect(within(await list()).getAllByRole('listitem')).toHaveLength(2)
    expect(calls).toEqual([{ method: 'GET', url: DICTIONARY_URL, body: null }])
  })

  it('overwrites the same surface with PUT and shows what the server saved', async () => {
    const calls = fakeServer()
    render(<DictionaryPage />)
    await list()

    fireEvent.change(within(addForm()).getByLabelText('表記'), { target: { value: '子狐' } })
    fireEvent.change(within(addForm()).getByLabelText('読み'), { target: { value: 'コギツネ' } })
    fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

    await vi.waitFor(() => expect(screen.getByText('コギツネ')).toBeDefined())
    expect(calls.at(-1)).toEqual({
      method: 'PUT',
      url: DICTIONARY_URL,
      body: [{ surface: '子狐', kana: 'コギツネ', note: '' }, ENTRIES[1]],
    })
    expect(within(await list()).getAllByRole('listitem')).toHaveLength(2)
  })

  it('deletes an entry with PUT', async () => {
    const calls = fakeServer()
    render(<DictionaryPage />)
    await list()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を削除' }))

    await vi.waitFor(() => expect(screen.queryByText('子狐')).toBeNull())
    expect(calls.at(-1)).toEqual({ method: 'PUT', url: DICTIONARY_URL, body: [ENTRIES[1]] })
  })

  it('shows an error when the dictionary cannot be loaded', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({}, 500)))
    render(<DictionaryPage />)

    expect((await screen.findByRole('alert')).textContent).toBe(
      '辞書を読み込めませんでした。サーバーの状態を確かめてください',
    )
    expect(screen.queryByRole('form', { name: 'ことばを追加' })).toBeNull()
  })
})
