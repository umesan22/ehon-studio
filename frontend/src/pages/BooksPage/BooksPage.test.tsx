import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '../../api/client'
import type { BookSummary } from '../../types'
import BooksPage from './BooksPage'

function summary(overrides: Partial<BookSummary> = {}): BookSummary {
  return {
    id: 'aaaa0001',
    title: 'こぎつねの ぼうけん',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    page_count: 5,
    cover: 'page_001_text.png',
    status: 'done',
    // Noon of 2026-12-16 in the local time of the tests, so the page shows that day in any time zone.
    created_at: new Date(2026, 11, 16, 12).toISOString(),
    ...overrides,
  }
}

function serve(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>(async () => {
    if (response instanceof Error) throw response
    return response
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderPage() {
  render(
    <MemoryRouter>
      <BooksPage />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('BooksPage', () => {
  it('shows a card that links to each book, in the order of the API', async () => {
    const fetchMock = serve(
      new Response(
        JSON.stringify([
          summary(),
          summary({ id: 'aaaa0002', title: '', request_text: '雨の日の話', page_count: 3, cover: null }),
        ]),
      ),
    )
    renderPage()

    expect(screen.getByText('読み込んでいます')).toBeDefined()
    const cards = within(await screen.findByRole('list', { name: '作った絵本' })).getAllByRole('link')
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE}/books`)
    expect(cards.map((card) => card.getAttribute('href'))).toEqual(['/books/aaaa0001', '/books/aaaa0002'])

    const [first, second] = cards
    expect(within(first).getByText('こぎつねの ぼうけん')).toBeDefined()
    expect(within(first).getByText('5ページ')).toBeDefined()
    expect(within(first).getByText('2026年12月16日')).toBeDefined()
    expect(first.querySelector('img')?.getAttribute('src')).toBe(
      `${API_BASE}/books/aaaa0001/files/page_001_text.png?r=0`,
    )

    expect(within(second).getByText('雨の日の話')).toBeDefined()
    expect(within(second).getByText('3ページ')).toBeDefined()
    expect(second.querySelector('img')).toBeNull()
    expect(second.querySelector('[data-empty="true"]')).not.toBeNull()
  })

  it('shows the status of a book that is being made or has a failed page', async () => {
    serve(
      new Response(
        JSON.stringify([
          summary({ id: 'aaaa0001', status: 'making' }),
          summary({ id: 'aaaa0002', status: 'failed' }),
          summary({ id: 'aaaa0003', status: 'done' }),
        ]),
      ),
    )
    renderPage()

    const [making, failed, done] = within(await screen.findByRole('list', { name: '作った絵本' })).getAllByRole(
      'link',
    )
    expect(within(making).getByText('作っています')).toBeDefined()
    expect(within(failed).getByText('うまく作れなかったページがあります')).toBeDefined()
    expect(within(done).queryByText('作っています')).toBeNull()
    expect(within(done).queryByText('うまく作れなかったページがあります')).toBeNull()
  })

  it('leaves out only the date of a book whose created_at is not a date', async () => {
    serve(
      new Response(
        JSON.stringify([
          summary({ id: 'aaaa0001' }),
          summary({ id: 'aaaa0002', page_count: 3, created_at: 'not a date' }),
        ]),
      ),
    )
    renderPage()

    const [good, bad] = within(await screen.findByRole('list', { name: '作った絵本' })).getAllByRole('link')
    expect(within(good).getByText('2026年12月16日')).toBeDefined()
    expect(within(bad).getByText('こぎつねの ぼうけん')).toBeDefined()
    expect(within(bad).getByText('3ページ')).toBeDefined()
    expect(bad.querySelector('time')).toBeNull()
  })

  it('shows a link to a new book when there are no books', async () => {
    serve(new Response(JSON.stringify([])))
    renderPage()

    expect(await screen.findByText(/まだ絵本がありません/)).toBeDefined()
    expect(screen.getByRole('link', { name: '新しい絵本' }).getAttribute('href')).toBe('/')
    expect(screen.queryByRole('list', { name: '作った絵本' })).toBeNull()
  })

  it.each([
    ['the server returns an error', new Response('', { status: 500 })],
    ['the server cannot be reached', new TypeError('Failed to fetch')],
  ])('shows an error when %s', async (_case, response) => {
    serve(response)
    renderPage()

    expect((await screen.findByRole('alert')).textContent).toBe(
      '絵本の一覧を読み込めませんでした。サーバーの状態を確かめてください',
    )
  })
})
