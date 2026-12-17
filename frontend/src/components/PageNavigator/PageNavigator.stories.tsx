import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { fn } from 'storybook/test'
import PageNavigator from '@/components/PageNavigator/PageNavigator'

const meta = {
  title: '画面/PageNavigator',
  component: PageNavigator,
  args: { current: 2, total: 5, onMove: fn() },
} satisfies Meta<typeof PageNavigator>

export default meta

type Story = StoryObj<typeof meta>

export const Middle: Story = {
  name: '途中のページ',
}

export const First: Story = {
  name: '最初のページ',
  args: { current: 1, total: 5 },
}

export const Last: Story = {
  name: '最後のページ',
  args: { current: 12, total: 12 },
}

export const Interactive: Story = {
  name: '動かしてみる',
  render: function Render(args) {
    const [current, setCurrent] = useState(1)
    return <PageNavigator {...args} current={current} onMove={setCurrent} />
  },
}
