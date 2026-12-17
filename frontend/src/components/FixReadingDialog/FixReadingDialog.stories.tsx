import type { Meta, StoryObj } from '@storybook/react-vite'
import { fn } from 'storybook/test'
import FixReadingDialog from '@/components/FixReadingDialog/FixReadingDialog'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

function fakeServer({ putStatus = 200 } = {}) {
  return () => {
    const originalFetch = globalThis.fetch
    setFetch(async (_input: RequestInfo | URL, init?: RequestInit) => {
      await new Promise((resolve) => setTimeout(resolve, 400))
      if (init?.method === 'PUT') return new Response(init.body, { status: putStatus })
      return new Response(JSON.stringify([{ surface: 'コン', kana: 'こん', note: 'こぎつね' }]), { status: 200 })
    })
    return () => setFetch(originalFetch)
  }
}

const meta = {
  title: '画面/FixReadingDialog',
  component: FixReadingDialog,
  args: { bookId: 'book', word: '方', hasAudio: true, onClose: fn(), onSaved: fn() },
  beforeEach: fakeServer(),
} satisfies Meta<typeof FixReadingDialog>

export default meta

type Story = StoryObj<typeof meta>

export const WithAudio: Story = {
  name: '音声があるページ',
}

export const WithoutAudio: Story = {
  name: '音声がないページ',
  args: { hasAudio: false },
}

export const SaveFails: Story = {
  name: '辞書の保存に失敗する',
  beforeEach: fakeServer({ putStatus: 500 }),
}
