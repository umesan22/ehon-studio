import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent, within } from 'storybook/test'
import { ApiError } from '@/api/books'
import DeleteBookDialog from '@/components/DeleteBookDialog/DeleteBookDialog'

const meta = {
  title: '画面/DeleteBookDialog',
  component: DeleteBookDialog,
  args: { title: 'こぎつねの ぼうけん', onDelete: fn(), onClose: fn() },
} satisfies Meta<typeof DeleteBookDialog>

export default meta

type Story = StoryObj<typeof meta>

export const Confirm: Story = {
  name: '確認',
}

export const Deleting: Story = {
  name: '削除中',
  args: { onDelete: fn(() => new Promise<void>(() => undefined)) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '削除する' }))
    await expect(canvas.getByRole('button', { name: 'やめる' })).toBeDisabled()
  },
}

export const Busy: Story = {
  name: '409 のエラー',
  args: { onDelete: fn(() => Promise.reject(new ApiError('DELETE /books/book failed: 409', 409))) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.click(canvas.getByRole('button', { name: '削除する' }))
    await expect(await canvas.findByRole('alert')).toHaveTextContent('作っている途中のページがあるので削除できません')
  },
}
