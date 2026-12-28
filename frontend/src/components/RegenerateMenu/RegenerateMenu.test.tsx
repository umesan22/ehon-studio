import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import RegenerateMenu from '@/components/RegenerateMenu/RegenerateMenu'
import type { RegenerateTarget } from '@/types'

afterEach(() => {
  cleanup()
})

function labels(): string[] {
  return screen.getAllByRole('button').map((button) => button.textContent ?? '')
}

describe('RegenerateMenu', () => {
  it('offers to make the audio again when the page has audio', () => {
    render(<RegenerateMenu hasAudio onSelect={vi.fn<(t: RegenerateTarget) => void>()} />)

    expect(labels()).toEqual([
      '絵を作り直す',
      '本文に合わせて絵を作り直す',
      '文字を入れ直す',
      '読み上げを作り直す',
      'あらすじに沿って本文から作り直す',
    ])
  })

  it('offers to add the audio when the page has none', () => {
    render(<RegenerateMenu hasAudio={false} onSelect={vi.fn<(t: RegenerateTarget) => void>()} />)

    expect(labels()).toEqual([
      '絵を作り直す',
      '本文に合わせて絵を作り直す',
      '文字を入れ直す',
      '読み上げを追加する',
      'あらすじに沿って本文から作り直す',
    ])
  })

  it.each([
    [true, '絵を作り直す', 'image'],
    [true, '本文に合わせて絵を作り直す', 'image_prompt'],
    [true, '文字を入れ直す', 'text'],
    [true, '読み上げを作り直す', 'audio'],
    [false, '読み上げを追加する', 'audio'],
    [true, 'あらすじに沿って本文から作り直す', 'all'],
  ])('passes the target of each item (audio: %s, %s)', (hasAudio, label, target) => {
    const onSelect = vi.fn<(t: RegenerateTarget) => void>()
    render(<RegenerateMenu hasAudio={hasAudio} onSelect={onSelect} />)

    fireEvent.click(screen.getByRole('button', { name: label }))

    expect(onSelect).toHaveBeenCalledExactlyOnceWith(target)
  })

  it('disables every item', () => {
    render(<RegenerateMenu hasAudio disabled onSelect={vi.fn<(t: RegenerateTarget) => void>()} />)

    for (const button of screen.getAllByRole('button') as HTMLButtonElement[]) {
      expect(button.disabled).toBe(true)
    }
  })
})
