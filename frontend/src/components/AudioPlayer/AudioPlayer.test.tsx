import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AudioPlayer from '@/components/AudioPlayer/AudioPlayer'

let play: ReturnType<typeof vi.fn<() => Promise<void>>>
let pause: ReturnType<typeof vi.fn<() => void>>

beforeEach(() => {
  // jsdom does not play media.
  play = vi.fn<() => Promise<void>>().mockResolvedValue(undefined)
  pause = vi.fn<() => void>()
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(play)
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(pause)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function audio(): HTMLAudioElement {
  const element = document.querySelector('audio')
  if (!element) throw new Error('no audio element')
  return element
}

describe('AudioPlayer', () => {
  it('loads the audio only when played', () => {
    render(<AudioPlayer src="http://server/page_001.wav" />)

    expect(audio().getAttribute('src')).toBe('http://server/page_001.wav')
    expect(audio().getAttribute('preload')).toBe('none')
    expect(play).not.toHaveBeenCalled()
  })

  it('plays, stops and plays again', () => {
    render(<AudioPlayer src="a.wav" />)

    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))
    expect(play).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: '止める' }))
    expect(pause).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))
    expect(play).toHaveBeenCalledTimes(2)
  })

  it('shows the play button again when the audio ends', () => {
    render(<AudioPlayer src="a.wav" />)
    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))

    fireEvent.ended(audio())

    expect(screen.getByRole('button', { name: '読み上げを聞く' })).toBeDefined()
  })

  it('shows the play button again when src changes while playing', () => {
    const { rerender } = render(<AudioPlayer src="a.wav?r=1" />)
    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))
    expect(screen.getByRole('button', { name: '止める' })).toBeDefined()

    rerender(<AudioPlayer src="a.wav?r=2" />)

    expect(screen.getByRole('button', { name: '読み上げを聞く' })).toBeDefined()
    expect(audio().getAttribute('src')).toBe('a.wav?r=2')
  })

  it.each(['pause', 'emptied'] as const)('shows the play button again when the audio fires %s', (type) => {
    render(<AudioPlayer src="a.wav" />)
    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))

    fireEvent(audio(), new Event(type))

    expect(screen.getByRole('button', { name: '読み上げを聞く' })).toBeDefined()
  })

  it('shows the play button again when the audio cannot be played', async () => {
    play.mockRejectedValue(new Error('not allowed'))
    render(<AudioPlayer src="a.wav" />)

    fireEvent.click(screen.getByRole('button', { name: '読み上げを聞く' }))

    expect(await screen.findByRole('button', { name: '読み上げを聞く' })).toBeDefined()
  })
})
