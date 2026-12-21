import type { Meta, StoryObj } from '@storybook/react-vite'
import { MemoryRouter } from 'react-router'
import BooksPage from '@/pages/BooksPage/BooksPage'
import type { BookSummary } from '@/types'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

function summary(overrides: Partial<BookSummary>): BookSummary {
  return {
    id: 'aaaa0001',
    title: '',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    page_count: 5,
    // Storybook has no server for the pictures, so the covers are empty frames.
    cover: null,
    status: 'done',
    created_at: '2026-12-16T12:00:00Z',
    ...overrides,
  }
}

const BOOKS: BookSummary[] = [
  summary({ id: 'aaaa0001', title: 'こぎつねの ぼうけん' }),
  summary({ id: 'aaaa0002', title: 'あめの ひの おさんぽ', page_count: 3, created_at: '2026-12-10T12:00:00Z' }),
  summary({ id: 'aaaa0003', request_text: '宇宙に行くクマの話', page_count: 8, created_at: '2026-12-01T12:00:00Z' }),
]

const IN_PROGRESS: BookSummary[] = [
  summary({ id: 'aaaa0004', request_text: '海で泳ぐペンギンの話', page_count: 2, status: 'making' }),
  summary({ id: 'aaaa0005', title: 'ねむれない よる', status: 'failed', created_at: '2026-12-12T12:00:00Z' }),
  summary({ id: 'aaaa0006', title: 'ゆきの あさ', status: 'canceled', created_at: '2026-12-11T12:00:00Z' }),
  ...BOOKS,
]

function fakeServer(books: BookSummary[], status = 200) {
  return () => {
    const originalFetch = globalThis.fetch
    setFetch(async (_input: RequestInfo | URL, init?: RequestInit) => {
      await new Promise((resolve) => setTimeout(resolve, 300))
      if (init?.method === 'DELETE') return new Response(null, { status: 204 })
      return new Response(JSON.stringify(books), { status })
    })
    return () => setFetch(originalFetch)
  }
}

const meta = {
  title: '画面/BooksPage',
  component: BooksPage,
  decorators: [
    (Story) => (
      <MemoryRouter>
        <Story />
      </MemoryRouter>
    ),
  ],
  beforeEach: fakeServer(BOOKS),
} satisfies Meta<typeof BooksPage>

export default meta

type Story = StoryObj<typeof meta>

export const Books: Story = {
  name: '何冊かある',
}

export const Empty: Story = {
  name: '0冊',
  beforeEach: fakeServer([]),
}

export const InProgress: Story = {
  name: '作っている途中と失敗がある',
  beforeEach: fakeServer(IN_PROGRESS),
}

export const LoadFails: Story = {
  name: '読み込みに失敗する',
  beforeEach: fakeServer([], 500),
}
