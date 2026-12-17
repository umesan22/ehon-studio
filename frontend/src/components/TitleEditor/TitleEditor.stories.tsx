import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent, within } from 'storybook/test'
import { ApiError } from '@/api/books'
import TitleEditor from '@/components/TitleEditor/TitleEditor'

const meta = {
  title: '画面/TitleEditor',
  component: TitleEditor,
  args: { title: 'こぎつねの ぼうけん', disabled: false, onSave: fn(() => Promise.resolve()) },
} satisfies Meta<typeof TitleEditor>

export default meta

type Story = StoryObj<typeof meta>

export const Shown: Story = {
  name: '表示',
}

export const Editing: Story = {
  name: '編集中',
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '題名を変える' }))
    await expect(canvas.getByRole('textbox', { name: '題名' })).toHaveFocus()
  },
}

export const Saving: Story = {
  name: '保存中',
  args: { onSave: fn(() => new Promise<void>(() => undefined)) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '題名を変える' }))
    const input = canvas.getByRole('textbox', { name: '題名' })
    await userEvent.clear(input)
    await userEvent.type(input, 'こぎつねの おつかい')
    await userEvent.click(canvas.getByRole('button', { name: '保存' }))
    await expect(canvas.getByRole('button', { name: 'やめる' })).toBeDisabled()
  },
}

export const Failed: Story = {
  name: 'エラー',
  args: { onSave: fn(() => Promise.reject(new ApiError('PATCH /books/book failed: 409', 409))) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '題名を変える' }))
    const input = canvas.getByRole('textbox', { name: '題名' })
    await userEvent.clear(input)
    await userEvent.type(input, 'こぎつねの おつかい')
    await userEvent.click(canvas.getByRole('button', { name: '保存' }))
    await expect(await canvas.findByRole('alert')).toHaveTextContent(
      '作っている途中のページがあるので題名を変えられません',
    )
  },
}

export const Disabled: Story = {
  name: '変えられない',
  args: { disabled: true },
}
