import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PageNavigator from '@/components/PageNavigator/PageNavigator'

type Props = Parameters<typeof PageNavigator>[0]

function renderNavigator(props: Partial<Props> = {}) {
  const onMove = vi.fn<(page: number) => void>()
  render(<PageNavigator current={2} total={5} onMove={onMove} {...props} />)
  return { onMove }
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

afterEach(() => {
  cleanup()
})

describe('PageNavigator', () => {
  it('shows the page shown and the number of pages', () => {
    renderNavigator()

    expect(screen.getByText('2 / 5')).toBeDefined()
  })

  it('moves to the page before and after', () => {
    const { onMove } = renderNavigator()

    fireEvent.click(button('前へ'))
    fireEvent.click(button('次へ'))

    expect(onMove.mock.calls).toEqual([[1], [3]])
  })

  it('cannot go before the first page', () => {
    renderNavigator({ current: 1 })

    expect(button('前へ').disabled).toBe(true)
    expect(button('次へ').disabled).toBe(false)
  })

  it('cannot go after the last page', () => {
    renderNavigator({ current: 5 })

    expect(button('前へ').disabled).toBe(false)
    expect(button('次へ').disabled).toBe(true)
  })

  it('has no button to make the next page', () => {
    renderNavigator()

    expect(screen.queryByRole('button', { name: '次のページを作る' })).toBeNull()
    expect(screen.getAllByRole('button')).toHaveLength(2)
  })
})
