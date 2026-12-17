import type { Meta, StoryObj } from '@storybook/react-vite'
import { fn } from 'storybook/test'
import RegenerateMenu from '@/components/RegenerateMenu/RegenerateMenu'

const meta = {
  title: '画面/RegenerateMenu',
  component: RegenerateMenu,
  args: { hasAudio: true, disabled: false, onSelect: fn() },
} satisfies Meta<typeof RegenerateMenu>

export default meta

type Story = StoryObj<typeof meta>

export const WithAudio: Story = {
  name: '音声があるページ',
}

export const WithoutAudio: Story = {
  name: '音声がないページ',
  args: { hasAudio: false },
}

export const Disabled: Story = {
  name: '押せないとき',
  args: { disabled: true },
}
