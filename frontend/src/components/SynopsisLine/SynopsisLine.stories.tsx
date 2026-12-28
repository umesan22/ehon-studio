import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent, within } from 'storybook/test'
import { ApiError } from '@/api/books'
import SynopsisLine from '@/components/SynopsisLine/SynopsisLine'

const meta = {
  title: '画面/SynopsisLine',
  component: SynopsisLine,
  args: {
    line: 'コンが もりで どんぐりを みつける。',
    disabled: false,
    onSave: fn(() => Promise.resolve()),
    onEditingChange: fn(),
  },
} satisfies Meta<typeof SynopsisLine>

export default meta

type Story = StoryObj<typeof meta>

export const Shown: Story = {
  name: '表示',
}

export const Empty: Story = {
  name: '空の行',
  args: { line: '' },
}

export const Editing: Story = {
  name: '編集中',
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: 'あらすじを編集' }))
    await expect(canvas.getByRole('textbox', { name: 'あらすじ' })).toHaveFocus()
  },
}

export const Failed: Story = {
  name: 'エラー',
  args: { onSave: fn(() => Promise.reject(new ApiError('PUT /books/book/synopsis/1 failed: 409', 409))) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: 'あらすじを編集' }))
    const field = canvas.getByRole('textbox', { name: 'あらすじ' })
    await userEvent.clear(field)
    await userEvent.type(field, 'コンが かわへ いく。')
    await userEvent.click(canvas.getByRole('button', { name: '保存' }))
    await expect(await canvas.findByRole('alert')).toHaveTextContent(
      '作っている途中のページがあるのであらすじを変えられません',
    )
  },
}

export const Disabled: Story = {
  name: '変えられない',
  args: { disabled: true },
}

export const ReadOnly: Story = {
  name: 'サンプルの絵本',
  args: { readOnly: true },
}
