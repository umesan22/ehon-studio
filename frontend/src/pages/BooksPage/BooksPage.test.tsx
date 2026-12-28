import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import BooksPage from '@/pages/BooksPage/BooksPage'
import type { BookSummary } from '@/types'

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

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true
  }
})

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

  it('links a draft to its synopsis and shows that it is being checked', async () => {
    serve(
      new Response(
        JSON.stringify([summary({ status: 'draft', title: '', request_text: '', page_count: 0, cover: null })]),
      ),
    )
    renderPage()

    const card = within(await screen.findByRole('list', { name: '作った絵本' })).getByRole('link')
    expect(card.getAttribute('href')).toBe('/books/aaaa0001/synopsis')
    expect(within(card).getByText('あらすじの確認中')).toBeDefined()
    expect(within(card).getByText('題名のない絵本')).toBeDefined()
    expect(within(card).queryByText('0ページ')).toBeNull()
    expect((screen.getByRole('button', { name: '『題名のない絵本』を削除' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('shows the status of a book that is being made, has a failed page or was stopped', async () => {
    serve(
      new Response(
        JSON.stringify([
          summary({ id: 'aaaa0001', status: 'making' }),
          summary({ id: 'aaaa0002', status: 'failed' }),
          summary({ id: 'aaaa0003', status: 'done' }),
          summary({ id: 'aaaa0004', status: 'canceled' }),
        ]),
      ),
    )
    renderPage()

    const [making, failed, done, canceled] = within(
      await screen.findByRole('list', { name: '作った絵本' }),
    ).getAllByRole('link')
    expect(within(making).getByText('作っています')).toBeDefined()
    expect(within(failed).getByText('うまく作れなかったページがあります')).toBeDefined()
    expect(within(canceled).getByText('作るのをやめたページがあります')).toBeDefined()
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

  describe('deleting a book', () => {
    const BOOKS = [summary(), summary({ id: 'aaaa0002', title: '', request_text: '雨の日の話' })]

    function deleteServer(deleteResponse: () => Response | Promise<Response>, books: BookSummary[] = BOOKS) {
      const fetchMock = vi.fn<typeof fetch>(async (_input, init) =>
        init?.method === 'DELETE' ? deleteResponse() : new Response(JSON.stringify(books)),
      )
      vi.stubGlobal('fetch', fetchMock)
      return fetchMock
    }

    function deleteCalls(fetchMock: ReturnType<typeof deleteServer>): string[] {
      return fetchMock.mock.calls.filter(([, init]) => init?.method === 'DELETE').map(([input]) => String(input))
    }

    function cardLinks(): string[] {
      return within(screen.getByRole('list', { name: '作った絵本' }))
        .getAllByRole('link')
        .map((card) => card.getAttribute('href') ?? '')
    }

    async function openDialog(name: string): Promise<HTMLElement> {
      fireEvent.click(await screen.findByRole('button', { name }))
      return screen.getByRole('dialog', { name: '絵本を削除しますか？' })
    }

    it('has a delete button for each book, beside its card', async () => {
      deleteServer(() => new Response(null, { status: 204 }))
      renderPage()

      const list = await screen.findByRole('list', { name: '作った絵本' })
      const [first, second] = within(list).getAllByRole('listitem')
      expect(within(first).getByRole('button', { name: '『こぎつねの ぼうけん』を削除' })).toBeDefined()
      expect(within(second).getByRole('button', { name: '『雨の日の話』を削除' })).toBeDefined()
      for (const card of within(list).getAllByRole('link')) {
        expect(within(card).queryByRole('button')).toBeNull()
      }
    })

    it('cannot delete a book that is being made', async () => {
      deleteServer(
        () => new Response(null, { status: 204 }),
        [summary({ id: 'aaaa0001', status: 'making' }), summary({ id: 'aaaa0002', title: '雨の日', status: 'failed' })],
      )
      renderPage()

      const making = (await screen.findByRole('button', { name: '『こぎつねの ぼうけん』を削除' })) as HTMLButtonElement
      expect(making.disabled).toBe(true)
      expect((screen.getByRole('button', { name: '『雨の日』を削除' }) as HTMLButtonElement).disabled).toBe(false)
    })

    it('asks with the title of the book and closes with やめる without deleting', async () => {
      const fetchMock = deleteServer(() => new Response(null, { status: 204 }))
      renderPage()

      const dialog = await openDialog('『雨の日の話』を削除')

      expect(within(dialog).getByText(/『雨の日の話』を削除します。/)).toBeDefined()
      expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'やめる' }))
      fireEvent.click(within(dialog).getByRole('button', { name: 'やめる' }))
      expect(screen.queryByRole('dialog')).toBeNull()
      expect(deleteCalls(fetchMock)).toEqual([])
      expect(cardLinks()).toHaveLength(2)
    })

    it.each([
      ['deleting it', 204],
      ['it is already gone', 404],
    ])('takes the book out of the list after %s', async (_name, status) => {
      const fetchMock = deleteServer(() => new Response(null, { status }))
      renderPage()
      const dialog = await openDialog('『こぎつねの ぼうけん』を削除')

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(deleteCalls(fetchMock)).toEqual([`${API_BASE}/books/aaaa0001`])
      expect(cardLinks()).toEqual(['/books/aaaa0002'])
    })

    it('says there are no books once the last one is deleted', async () => {
      deleteServer(() => new Response(null, { status: 204 }), [summary()])
      renderPage()
      const dialog = await openDialog('『こぎつねの ぼうけん』を削除')

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      expect(await screen.findByText(/まだ絵本がありません/)).toBeDefined()
    })

    it.each([
      ['409', 409, '作っている途中のページがあるので削除できません'],
      ['500', 500, '絵本を削除できませんでした。サーバーの状態を確かめてください'],
    ])('keeps the book and tells why on %s', async (_name, status, message) => {
      deleteServer(() => new Response('{}', { status }))
      renderPage()
      const dialog = await openDialog('『こぎつねの ぼうけん』を削除')

      fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }))

      expect((await within(dialog).findByRole('alert')).textContent).toBe(message)
      expect((within(dialog).getByRole('button', { name: '削除する' }) as HTMLButtonElement).disabled).toBe(false)
      expect(cardLinks()).toHaveLength(2)
    })
  })
})
