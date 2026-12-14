import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { fn } from 'storybook/test'
import PageNavigator, { MAX_PAGES } from './PageNavigator'

function setFetch(value: unknown): void {
  Object.defineProperty(globalThis, 'fetch', { value, configurable: true, writable: true })
}

// POST /books/{id}/pages answers with the next page, or with ``status`` when it is not 202.
function fakeServer({ status = 202, delayMs = 400 } = {}) {
  return () => {
    const originalFetch = globalThis.fetch
    let pages = 0
    setFetch(async () => {
      await new Promise((resolve) => setTimeout(resolve, delayMs))
      pages += 1
      const body = status === 202 ? { job_id: `job${pages}`, page_index: pages } : { detail: 'failed' }
      return new Response(JSON.stringify(body), { status })
    })
    return () => setFetch(originalFetch)
  }
}

const meta = {
  title: '画面/PageNavigator',
  component: PageNavigator,
  args: { bookId: 'book', current: 2, total: 5, making: false, onMove: fn(), onAdded: fn() },
  beforeEach: fakeServer(),
} satisfies Meta<typeof PageNavigator>

export default meta

type Story = StoryObj<typeof meta>

export const Middle: Story = {
  name: '途中のページ',
}

export const First: Story = {
  name: '1ページだけ',
  args: { current: 1, total: 1 },
}

export const Making: Story = {
  name: 'ページを作っている途中',
  args: { current: 3, total: 3, making: true },
}

export const Full: Story = {
  name: `${MAX_PAGES}ページまで作った`,
  args: { current: MAX_PAGES, total: MAX_PAGES },
}

export const AddFails: Story = {
  name: '次のページを作れない',
  beforeEach: fakeServer({ status: 409 }),
}

export const Interactive: Story = {
  name: '動かしてみる',
  render: function Render(args) {
    const [current, setCurrent] = useState(1)
    const [total, setTotal] = useState(1)
    return (
      <PageNavigator
        {...args}
        current={current}
        total={total}
        onMove={setCurrent}
        onAdded={() => {
          setTotal((t) => t + 1)
          setCurrent(total + 1)
        }}
      />
    )
  },
}
