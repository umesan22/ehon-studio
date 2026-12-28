import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import BookForm from '@/components/BookForm/BookForm'
import NewBookPage from '@/pages/NewBookPage/NewBookPage'
import type { CreateBookRequest } from '@/types'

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

function pageCount(): HTMLInputElement {
  return screen.getByLabelText('ページ数') as HTMLInputElement
}

function radio(name: string): HTMLInputElement {
  return screen.getByRole('radio', { name }) as HTMLInputElement
}

function ageHelpButton(): HTMLButtonElement {
  return screen.getByRole('button', { name: '対象年齢の説明' }) as HTMLButtonElement
}

function submitButton(): HTMLButtonElement {
  return screen.getByRole('button', { name: 'すぐ絵本を作る' }) as HTMLButtonElement
}

function renderNewBookPage(): void {
  render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route path="/" element={<NewBookPage />} />
        <Route path="/books/:id" element={<p>book screen</p>} />
        <Route path="/books/:id/synopsis" element={<p>synopsis screen</p>} />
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
    expect(radio('横長（4:3）').checked).toBe(true)
    expect(radio('縦長（3:4）').checked).toBe(false)
    expect(pageCount().value).toBe('5')
    expect([pageCount().type, pageCount().min, pageCount().max, pageCount().step]).toEqual(['number', '3', '12', '1'])
  })

  it.each(['2', '13', '3.5', '', 'abc'])('does not submit %j pages and shows a message', (value) => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.change(pageCount(), { target: { value } })
    fireEvent.click(submitButton())

    expect(screen.getByRole('alert').textContent).toBe('ページ数は3から12までの整数で入力してください')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it.each([3, 12])('submits %i pages', async (count) => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.change(pageCount(), { target: { value: String(count) } })
    fireEvent.click(submitButton())

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].page_count).toBe(count)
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

  it('has a help button for the age range and hides its tooltip at first', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    expect(ageHelpButton().type).toBe('button')
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('shows the tooltip while the mouse is on the help button', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    fireEvent.mouseEnter(ageHelpButton())
    expect(screen.getByRole('tooltip')).toBeDefined()

    fireEvent.mouseLeave(ageHelpButton())
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('shows the tooltip while the help button has focus and hides it on blur', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    fireEvent.focus(ageHelpButton())
    expect(screen.getByRole('tooltip')).toBeDefined()

    fireEvent.blur(ageHelpButton())
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('hides the tooltip on Escape', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    fireEvent.focus(ageHelpButton())
    fireEvent.keyDown(ageHelpButton(), { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).toBeNull()

    fireEvent.mouseEnter(ageHelpButton())
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('ties the tooltip to the help button', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    fireEvent.focus(ageHelpButton())
    const tooltip = screen.getByRole('tooltip')
    expect(tooltip.id).not.toBe('')
    expect(ageHelpButton().getAttribute('aria-describedby')).toBe(tooltip.id)
  })

  it('lists the hint of every age range in the tooltip and emphasizes the chosen one', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    fireEvent.focus(ageHelpButton())
    const rows = (): HTMLElement[] => within(screen.getByRole('tooltip')).getAllByRole('listitem')
    const emphasized = (): string[] =>
      rows()
        .filter((li) => li.querySelector('strong') !== null)
        .map((li) => li.textContent ?? '')
    expect(rows().map((li) => li.textContent)).toEqual([
      '0〜2歳: 1ページに1文、20文字まで。ひらがなだけで、擬音やくり返しを中心に書きます。',
      '3〜5歳: 1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。',
      '6〜8歳: 1ページに2〜3文、100文字まで。やさしい漢字にふりがなを付けて書きます。',
      '9〜11歳: 1ページに3〜4文、150文字まで。漢字にふりがなを付けて書きます。',
      '12歳〜: 1ページに4〜5文、200文字まで。漢字を使い、ふりがなは難しい語だけに付けます。',
    ])
    expect(emphasized()).toEqual(['3〜5歳: 1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。'])

    fireEvent.change(select('対象年齢'), { target: { value: '9-11' } })
    expect(emphasized()).toEqual(['9〜11歳: 1ページに3〜4文、150文字まで。漢字にふりがなを付けて書きます。'])
  })

  it('does not show a hint below the age range select', () => {
    render(<BookForm onSubmit={vi.fn<(r: CreateBookRequest) => Promise<void>>()} />)

    expect(select('対象年齢').hasAttribute('aria-describedby')).toBe(false)
    expect(select('対象年齢').parentElement?.querySelector(':scope > p')).toBeNull()
    expect(screen.queryByText('1ページに1〜2文、50文字まで。ひらがなとカタカナで書きます。')).toBeNull()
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
    expect(onSubmit).toHaveBeenCalledWith(
      {
        request_text: 'キツネの絵本',
        age_range: '3-5',
        art_style: 'watercolor',
        narration: true,
        page_count: 5,
        aspect: 'landscape',
        draft: false,
      },
      'now',
    )
  })

  it('submits the chosen values', async () => {
    const onSubmit = vi.fn<(r: CreateBookRequest) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: '雨の日に友だちを探すキツネの話' } })
    fireEvent.change(select('対象年齢'), { target: { value: '12+' } })
    fireEvent.change(select('絵のタッチ'), { target: { value: 'paper_cutout' } })
    fireEvent.click(radio('不要'))
    fireEvent.click(radio('縦長（3:4）'))
    fireEvent.change(pageCount(), { target: { value: '8' } })
    fireEvent.click(submitButton())

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit).toHaveBeenCalledWith(
      {
        request_text: '雨の日に友だちを探すキツネの話',
        age_range: '12+',
        art_style: 'paper_cutout',
        narration: false,
        page_count: 8,
        aspect: 'portrait',
        draft: false,
      },
      'now',
    )
  })
  it('submits a draft whose synopsis is made first', async () => {
    const onSubmit = vi.fn<(r: CreateBookRequest, m: string) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(screen.getByRole('button', { name: 'あらすじを作る' }))

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].draft).toBe(true)
    expect(onSubmit.mock.calls[0][1]).toBe('plan')
  })

  it('needs a theme to make the synopsis', () => {
    const onSubmit = vi.fn<(r: CreateBookRequest, m: string) => Promise<void>>()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.click(screen.getByRole('button', { name: 'あらすじを作る' }))

    expect(screen.getByRole('alert').textContent).toBe('作りたい絵本を入力してください')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('submits a draft to write by hand without a theme', async () => {
    const onSubmit = vi.fn<(r: CreateBookRequest, m: string) => Promise<void>>().mockResolvedValue()
    render(<BookForm onSubmit={onSubmit} />)

    fireEvent.click(screen.getByRole('button', { name: 'あらすじを自分で書く' }))

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ request_text: '', draft: true })
    expect(onSubmit.mock.calls[0][1]).toBe('write')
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

  it('does not call the API when the page count is wrong', () => {
    const fetchMock = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.change(pageCount(), { target: { value: '13' } })
    fireEvent.click(submitButton())

    expect(screen.getByRole('alert').textContent).toBe('ページ数は3から12までの整数で入力してください')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('creates the book, starts making its pages and moves to the book screen', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ job_id: 'j1' }), { status: 202 }))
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
      page_count: 5,
      aspect: 'landscape',
      draft: false,
    })
    const [generateUrl, generateInit] = fetchMock.mock.calls[1]
    expect(generateUrl).toBe(`${API_BASE}/books/b1/generate`)
    expect(generateInit?.method).toBe('POST')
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

  it('deletes the new book when starting its pages fails', async () => {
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

  it('makes the synopsis of a new draft and moves to the synopsis screen', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ job_id: 'j1' }), { status: 202 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(screen.getByRole('button', { name: 'あらすじを作る' }))

    expect(await screen.findByText('synopsis screen')).toBeDefined()
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string).draft).toBe(true)
    expect(fetchMock.mock.calls[1][0]).toBe(`${API_BASE}/books/b1/plan`)
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
  })

  it('opens the synopsis screen of a new draft to write by hand', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.click(screen.getByRole('button', { name: 'あらすじを自分で書く' }))

    expect(await screen.findByText('synopsis screen')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('deletes the new draft when making its synopsis fails', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'b1', pages: [] }), { status: 201 }))
      .mockResolvedValueOnce(new Response('{}', { status: 500 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    renderNewBookPage()

    fireEvent.change(textArea(), { target: { value: 'キツネの絵本' } })
    fireEvent.click(screen.getByRole('button', { name: 'あらすじを作る' }))

    expect((await screen.findByRole('alert')).textContent).toBe(FAILED_MESSAGE)
    expect(fetchMock.mock.calls[2][1]?.method).toBe('DELETE')
  })
})
