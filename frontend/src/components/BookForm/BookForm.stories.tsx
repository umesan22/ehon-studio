import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent, within } from 'storybook/test'
import BookForm from '@/components/BookForm/BookForm'

const meta = {
  title: '画面/BookForm',
  component: BookForm,
  args: { onSubmit: fn(async () => {}) },
} satisfies Meta<typeof BookForm>

export default meta

type Story = StoryObj<typeof meta>

export const Default: Story = {
  name: '入力前',
}

export const AgeHelpOpen: Story = {
  name: '対象年齢の説明を開いたところ',
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement)
    await userEvent.hover(canvas.getByRole('button', { name: '対象年齢の説明' }))
    await expect(await canvas.findByRole('tooltip')).toBeVisible()
  },
}
