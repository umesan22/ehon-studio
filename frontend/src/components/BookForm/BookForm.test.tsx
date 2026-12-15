import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '../../api/client'
import NewBookPage from '../../pages/NewBookPage/NewBookPage'
import type { CreateBookRequest } from '../../types'
import BookForm from './BookForm'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const FAILED_MESSAGE = '絵本を作れませんでした。サーバーの状態を確かめてください'

function textArea(): HTMLTextAreaElement {
  return screen.getByLabelText('作りたい絵本') as HTMLTextAreaElement
}

function select(label: string): HTMLSelectElement {
  return screen.getByLabelText(label) as HTMLSelectElement
}

function radio(name: string): HTMLInputElement {
  return screen.getByRole('radio', { name }) as HTMLInputElement
}

function submitButton(): HTMLButtonElement {
  return screen.getByRole('button', { name: '絵本を作る' }) as HTMLButtonElement
}

function renderNewBookPage(): void {
  render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route path="/" element={<NewBookPage />} />
        <Route path="/books/:id" element={<p>book screen</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('BookForm', () => {
  it('shows the initial values', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    expect(textArea().value).toBe('')
    expect(textArea().required).toBe(true)
    expect(textArea().placeholder).toBe('例: キツネの絵本')
    expect(select('対象年齢').value).toBe('3-5')
    expect(select('絵のタッチ').value).toBe('watercolor')
    expect(radio('要').checked).toBe(true)
    expect(radio('不要').checked).toBe(false)
  })

  it('lists every age range and art style', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    const options = (s: HTMLSelectElement): string[][] =>
      Array.from(s.options).map((o) => [o.value, o.textContent ?? ''])
    expect(options(select('対象年齢'))).toEqual([
      ['0-2', '0〜2歳'],
      ['3-5', '3〜5歳'],
      ['6-8', '6〜8歳'],
      ['9-11', '9〜11歳'],
      ['12+', '12歳〜'],
    ])
    expect(options(select('絵のタッチ'))).toEqual([
      ['watercolor', '水彩'],
      ['crayon', 'クレヨン'],
      ['colored_pencil', '色鉛筆'],
      ['paper_cutout', '切り絵'],
      ['anime', 'アニメ風'],
      ['oil', '油絵風'],
    ])
  })

  it('shows the hint of each age range and ties it to the select', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    const hint = (): string => {
      const id = select('対象年齢').getAttribute('aria-describedby') ?? ''
      return document.getElementById(id)?.textContent ?? ''
    }
    expect(hint()).toBe('1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。')

    const expected: [string, string][] = [
      ['0-2', '1ページに1文、20文字まで。ひらがなだけで、擬音やくり返しを中心に書きます。'],
      ['3-5', '1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。'],
      ['6-8', '1ページに2〜3文、100文字まで。やさしい漢字にふりがなを付けて書きます。'],
      ['9-11', '1ページに3〜4文、150文字まで。漢字にふりがなを付けて書きます。'],
      ['12+', '1ページに4〜5文、200文字まで。漢字を使い、ふりがなは難しい語だけに付けます。'],
    ]
    for (const [value, text] of expected) {
      fireEvent.change(select('対象年齢'), { target: { value } })
      expect(hint()).toBe(text)
    }
  })

  it('shows a message and does not submit when the text is empty', () => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.click(submitButton())
    expect(screen.getByRole('alert').textContent).toBe('作りたい絵本を入力してください')

    fireEvent.change(textArea(), { target: { value: '   ' } })
    fireEvent.click(submitButton())
    expect(screen.getByRole('alert').textContent).toBe('作りたい絵本を入力してください')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('submits the default values', async () => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(submitButton())

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit).toHaveBeenCalledWith({
      request_text: 'キツネの絵本',
      age_range: '3-5',
      art_style: 'watercolor',
      narration: true,
    })
  })

  it('submits the chosen values', async () => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: '雨の日に友だちを探すキツネの話' } })
    fireEvent.change(select('対象年齢'), { target: { value: '12+' } })
    fireEvent.change(select('絵のタッチ'), { target: { value: 'paper_cutout' } })
    fireEvent.click(radio('不要'))
    fireEvent.click(submitButton())

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit).toHaveBeenCalledWith({
      request_text: '雨の日に友だちを探すキツネの話',
      age_range: '12+',
      art_style: 'paper_cutout',
      narration: false,
    })
  })
})

describe('NewBookPage', () => {
  it('does not call the API when the text is empty', () => {
    const fetchMock = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.click(submitButton())

    expect(screen.getByRole('alert').textContent).toBe('作りたい絵本を入力してください')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('creates the book, queues the first page and moves to the book screen', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ job_id: 'j1', page_index: 1 }), { status: 202 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(submitButton())

    expect(await screen.findByText('book screen')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    const [booksUrl, booksInit] = fetchMock.mock.calls[0]
    expect(booksUrl).toBe(`${API_BASE}/books`)
    expect(booksInit?.method).toBe('POST')
    expect(JSON.parse(booksInit?.body as string)).toEqual({
      request_text: 'キツネの絵本',
      age_range: '3-5',
      art_style: 'watercolor',
      narration: true,
    })
    const [pagesUrl, pagesInit] = fetchMock.mock.calls[1]
    expect(pagesUrl).toBe(`${API_BASE}/books/b1/pages`)
    expect(pagesInit?.method).toBe('POST')
  })

  it('shows an error and stays when creating the book fails', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response('{}', { status: 500 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(submitButton())

    expect((await screen.findByRole('alert')).textContent).toBe(FAILED_MESSAGE)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(submitButton().disabled).toBe(false)
    expect(screen.queryByText('book screen')).toBeNull()
  })

  it('deletes the new book when queueing its first page fails', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response('{}', { status: 500 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(submitButton())

    expect((await screen.findByRole('alert')).textContent).toBe(FAILED_MESSAGE)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    const [deleteUrl, deleteInit] = fetchMock.mock.calls[2]
    expect(deleteUrl).toBe(`${API_BASE}/books/b1`)
    expect(deleteInit?.method).toBe('DELETE')
    expect(submitButton().disabled).toBe(false)
    expect(screen.queryByText('book screen')).toBeNull()
  })

  it('shows the same error when deleting the new book also fails', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response('{}', { status: 500 }))
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(submitButton())

    expect((await screen.findByRole('alert')).textContent).toBe(FAILED_MESSAGE)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(fetchMock.mock.calls[2][1]?.method).toBe('DELETE')
    expect(submitButton().disabled).toBe(false)
    expect(screen.queryByText('book screen')).toBeNull()
  })
})
