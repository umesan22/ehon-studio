import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '../../api/client'
import PageNavigator, { type StartedPage } from './PageNavigator'

type Props = Parameters<typeof PageNavigator>[0]

function renderNavigator(props: Partial<Props> = {}) {
  const onMove = vi.fn<(page: number) => void>()
  const onAdded = vi.fn<(started: StartedPage) => void>()
  render(
    <PageNavigator bookId="b1" current={2} total={5} making={false} onMove={onMove} onAdded={onAdded} {...props} />,
  )
  return { onMove, onAdded }
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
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

  it('makes the next page and passes its job', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json({ job_id: 'j3', page_index: 6 }, 202))
    vi.stubGlobal('fetch', fetchMock)
    const { onAdded } = renderNavigator()

    fireEvent.click(button('次のページを作る'))

    await vi.waitFor(() => expect(onAdded).toHaveBeenCalledExactlyOnceWith({ jobId: 'j3', pageIndex: 6 }))
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(`${API_BASE}/books/b1/pages`, { method: 'POST' })
  })

  it('shows an error when the next page cannot be made', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(json({ detail: 'x' }, 409)))
    const { onAdded } = renderNavigator()

    fireEvent.click(button('次のページを作る'))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '次のページを作れませんでした。サーバーの状態を確かめてください',
    )
    expect(onAdded).not.toHaveBeenCalled()
    expect(button('次のページを作る').disabled).toBe(false)
  })

  it('waits while a page is being made', () => {
    renderNavigator({ making: true })

    expect(button('次のページを作る').disabled).toBe(true)
    expect(screen.getByText('いまのページができあがると、次のページを作れます')).toBeDefined()
  })

  it('makes no page after the 12th', () => {
    const fetchMock = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', fetchMock)
    renderNavigator({ current: 12, total: 12 })

    expect(button('次のページを作る').disabled).toBe(true)
    expect(screen.getByText('1冊は12ページまでです')).toBeDefined()
    fireEvent.click(button('次のページを作る'))
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('can still make the 12th page', () => {
    renderNavigator({ current: 11, total: 11 })

    expect(button('次のページを作る').disabled).toBe(false)
  })
})
