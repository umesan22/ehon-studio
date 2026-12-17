import type { Meta, StoryObj } from '@storybook/react-vite'
import DictionaryPage from '@/pages/DictionaryPage/DictionaryPage'
import type { DictionaryEntry } from '@/types'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

const ENTRIES: DictionaryEntry[] = [
  { surface: '子狐', kana: 'こぎつね', note: 'お話に出てくる動物' },
  { surface: '一日', kana: 'ついたち', note: '月のはじめの日' },
]

// A server that keeps the dictionary while the story is open.
function fakeServer({ getStatus = 200, putStatus = 200 } = {}) {
  return () => {
    const originalFetch = globalThis.fetch
    let saved = JSON.stringify(ENTRIES)
    setFetch(async (_input: RequestInfo | URL, init?: RequestInit) => {
      await new Promise((resolve) => setTimeout(resolve, 300))
      if (init?.method === 'PUT') {
        if (putStatus === 200) saved = String(init.body)
        return new Response(init.body, { status: putStatus })
      }
      return new Response(saved, { status: getStatus })
    })
    return () => setFetch(originalFetch)
  }
}

const meta = {
  title: '画面/DictionaryPage',
  component: DictionaryPage,
  beforeEach: fakeServer(),
} satisfies Meta<typeof DictionaryPage>

export default meta

type Story = StoryObj<typeof meta>

export const Loaded: Story = {
  name: '辞書',
}

export const LoadFails: Story = {
  name: '読み込みに失敗する',
  beforeEach: fakeServer({ getStatus: 500 }),
}

export const SaveFails: Story = {
  name: '保存に失敗する',
  beforeEach: fakeServer({ putStatus: 500 }),
}
