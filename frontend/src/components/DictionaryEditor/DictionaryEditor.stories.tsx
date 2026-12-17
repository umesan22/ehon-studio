import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import DictionaryEditor from '@/components/DictionaryEditor/DictionaryEditor'
import type { DictionaryEntry } from '@/types'

const ENTRIES: DictionaryEntry[] = [
  { surface: '子狐', kana: 'こぎつね', note: 'お話に出てくる動物' },
  { surface: 'コン', kana: 'こん', note: '子狐の名前' },
  { surface: '一日', kana: 'ついたち', note: '月のはじめの日' },
]

// Keeps what was saved, as the page does with the server's answer.
function Editor({ initial, fails = false }: { initial: DictionaryEntry[]; fails?: boolean }) {
  const [entries, setEntries] = useState(initial)
  async function save(next: DictionaryEntry[]): Promise<void> {
    await new Promise((resolve) => setTimeout(resolve, 400))
    if (fails) throw new Error('PUT /dictionary failed: 500')
    setEntries(next)
  }
  return <DictionaryEditor entries={entries} onSave={save} />
}

const meta = {
  title: '画面/DictionaryEditor',
  component: Editor,
  args: { initial: ENTRIES },
} satisfies Meta<typeof Editor>

export default meta

type Story = StoryObj<typeof meta>

export const Entries: Story = {
  name: '登録したことば',
}

export const Empty: Story = {
  name: 'まだ何もない',
  args: { initial: [] },
}

export const SaveFails: Story = {
  name: '保存に失敗する',
  args: { fails: true },
}
