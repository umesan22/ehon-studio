import type { Meta, StoryObj } from '@storybook/react-vite'
import AudioPlayer from '@/components/AudioPlayer/AudioPlayer'

function toneUrl(seconds: number, hz: number): string {
  const rate = 8000
  const samples = Math.floor(rate * seconds)
  const view = new DataView(new ArrayBuffer(44 + samples * 2))
  const text = (offset: number, value: string): void =>
    [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)))
  text(0, 'RIFF')
  view.setUint32(4, 36 + samples * 2, true)
  text(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  text(36, 'data')
  view.setUint32(40, samples * 2, true)
  for (let i = 0; i < samples; i++) {
    view.setInt16(44 + i * 2, Math.sin((2 * Math.PI * hz * i) / rate) * 8000, true)
  }
  return URL.createObjectURL(new Blob([view], { type: 'audio/wav' }))
}

const meta = {
  title: '画面/AudioPlayer',
  component: AudioPlayer,
} satisfies Meta<typeof AudioPlayer>

export default meta

type Story = StoryObj<typeof meta>

export const Playable: Story = {
  name: '再生できる',
  args: { src: toneUrl(2, 440) },
}

export const Missing: Story = {
  name: '音声が届かない',
  args: { src: 'http://localhost:8765/books/missing/files/page_001.wav' },
}
