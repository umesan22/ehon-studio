import type { Meta, StoryObj } from '@storybook/react-vite'
import { fn } from 'storybook/test'
import BookForm from './BookForm'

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
