import type { Meta, StoryObj } from '@storybook/react-vite'
import { MemoryRouter } from 'react-router'
import SamplesPage from '@/pages/SamplesPage/SamplesPage'
import type { Book, Page } from '@/types'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

const PAGE: Page = {
  index: 1,
  text: 'こぎつねの コンは、もりの おくで ひかる きのみを みつけました。',
  reading: '',
  ruby: [],
  warnings: [],
  image_prompt: '',
  // Served by Storybook at samples/book/ (.storybook/main.ts).
  image: 'page_001.svg',
  image_with_text: 'page_001_text.svg',
  narration: true,
  audio: 'page_001.wav',
  tts_engine: 'kokoro',
  status: 'done',
  failed_stage: null,
}

function sample(title: string, pages: Page[]): Book {
  return {
    id: 'book',
    request_text: 'キツネの絵本',
    age_range: '3-5',
    art_style: 'watercolor',
    narration: true,
    page_count: pages.length,
    aspect: 'landscape',
    title,
    character_sheet: '',
    synopsis: '',
    reference_image: null,
    draft: false,
    created_at: '2026-12-11T00:00:00Z',
    pages,
  }
}

// The samples/index.json the build writes.
function fakeIndex(books: Book[], status = 200) {
  return () => {
    const originalFetch = globalThis.fetch
    setFetch(async () => {
      await new Promise((resolve) => setTimeout(resolve, 300))
      return new Response(JSON.stringify(books), { status })
    })
    return () => setFetch(originalFetch)
  }
}

const meta = {
  title: '画面/SamplesPage',
  component: SamplesPage,
  decorators: [
    (Story) => (
      <MemoryRouter>
        <Story />
      </MemoryRouter>
    ),
  ],
  beforeEach: fakeIndex([
    sample('コンと ひかる きのみ', [PAGE, { ...PAGE, index: 2 }, { ...PAGE, index: 3 }]),
    sample('', [{ ...PAGE, image_with_text: null }]),
  ]),
} satisfies Meta<typeof SamplesPage>

export default meta

type Story = StoryObj<typeof meta>

export const Loaded: Story = {
  name: 'サンプルの一覧',
}

export const Empty: Story = {
  name: 'サンプルがない',
  beforeEach: fakeIndex([]),
}

export const LoadFails: Story = {
  name: '読み込みに失敗する',
  beforeEach: fakeIndex([], 404),
}
