import type { Meta, StoryObj } from '@storybook/react-vite'
import { MemoryRouter, Route, Routes } from 'react-router'
import BookPage from '@/pages/BookPage/BookPage'
import type { Book, Page } from '@/types'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

// Storybook has no server for the files, so the pictures are empty frames and there is no audio.
function page(index: number, overrides: Partial<Page> = {}): Page {
  return {
    index,
    text: `${index}ページめの おはなし。`,
    reading: '',
    ruby: [],
    warnings: [],
    image_prompt: '',
    image: null,
    image_with_text: null,
    narration: false,
    audio: null,
    tts_engine: null,
    status: 'done',
    failed_stage: null,
    ...overrides,
  }
}

function book(pages: Page[]): Book {
  return {
    id: 'book',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: false,
    page_count: pages.length,
    aspect: 'landscape',
    title: 'こぎつねの ぼうけん',
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: false,
    created_at: '2026-12-16T12:00:00Z',
    pages,
  }
}

function fakeServer(loaded: Book, deleteStatus = 204, patchStatus = 200) {
  return () => {
    const originalFetch = globalThis.fetch
    setFetch(async (_input: RequestInfo | URL, init?: RequestInit) => {
      await new Promise((resolve) => setTimeout(resolve, 400))
      if (init?.method === 'DELETE') return new Response(null, { status: deleteStatus })
      if (init?.method === 'PATCH') {
        if (patchStatus !== 200) return new Response(JSON.stringify({ detail: 'failed' }), { status: patchStatus })
        const { title } = JSON.parse(String(init.body)) as { title: string }
        return new Response(JSON.stringify({ ...loaded, title }), { status: 200 })
      }
      return new Response(JSON.stringify(loaded), { status: 200 })
    })
    return () => setFetch(originalFetch)
  }
}

const DONE = book([page(1), page(2), page(3)])

const meta = {
  title: '画面/BookPage',
  component: BookPage,
  decorators: [
    (Story) => (
      <MemoryRouter initialEntries={['/books/book']}>
        <Routes>
          <Route path="/books/:id" element={<Story />} />
          <Route path="/books" element={<p>作った絵本の一覧に移りました</p>} />
        </Routes>
      </MemoryRouter>
    ),
  ],
  beforeEach: fakeServer(DONE),
} satisfies Meta<typeof BookPage>

export default meta

type Story = StoryObj<typeof meta>

export const Done: Story = {
  name: 'できあがった絵本',
}

export const Making: Story = {
  name: '作っている途中のページがある',
  beforeEach: fakeServer(
    book([page(1), page(2, { text: '', status: 'running' }), page(3, { text: '', status: 'pending' })]),
  ),
}

export const DeleteFails: Story = {
  name: '削除に失敗する',
  beforeEach: fakeServer(DONE, 500),
}

export const TitleFails: Story = {
  name: '題名の保存に失敗する',
  beforeEach: fakeServer(DONE, 204, 500),
}
