import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/books'
import TitleEditor from '@/components/TitleEditor/TitleEditor'

const BUSY_MESSAGE = '作っている途中のページがあるので題名を変えられません'
const FAILED_MESSAGE = '題名を保存できませんでした。サーバーの状態を確かめてください'

function renderEditor({
  title = 'コンと どんぐり',
  disabled = false,
  onSave = () => Promise.resolve(),
}: { title?: string; disabled?: boolean; onSave?: (title: string) => Promise<void> } = {}) {
  const saveMock = vi.fn<(title: string) => Promise<void>>(onSave)
  render(<TitleEditor title={title} disabled={disabled} onSave={saveMock} />)
  return { onSave: saveMock }
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

function input(): HTMLInputElement {
  return screen.getByRole('textbox', { name: '題名' }) as HTMLInputElement
}

function type(value: string): void {
  fireEvent.change(input(), { target: { value } })
}

afterEach(() => {
  cleanup()
})

describe('TitleEditor', () => {
  it('shows the title as a heading with a pencil button to change it', () => {
    renderEditor()

    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('コンと どんぐり')
    expect(button('題名を変える').disabled).toBe(false)
    expect(button('題名を変える').textContent).toBe('')
    expect(button('題名を変える').querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
    expect(screen.queryByRole('textbox')).toBeNull()
  })

  it('cannot be opened when disabled', () => {
    renderEditor({ disabled: true })

    expect(button('題名を変える').disabled).toBe(true)
  })

  it('opens an input with the title and the focus in it', () => {
    renderEditor()

    fireEvent.click(button('題名を変える'))

    expect(input().value).toBe('コンと どんぐり')
    expect(input().maxLength).toBe(40)
    expect(screen.queryByText('題名')).toBeNull()
    expect(document.activeElement).toBe(input())
    expect(button('保存')).toBeDefined()
    expect(button('やめる')).toBeDefined()
  })

  it('saves the trimmed title with 保存 and closes', async () => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type('  あめの ひの コン ')

    fireEvent.click(button('保存'))

    expect(onSave).toHaveBeenCalledWith('あめの ひの コン')
    await vi.waitFor(() => expect(screen.queryByRole('textbox')).toBeNull())
    expect(document.activeElement).toBe(button('題名を変える'))
  })

  it('saves with Enter', async () => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')

    fireEvent.submit(input())

    expect(onSave).toHaveBeenCalledWith('あめの ひの コン')
    await vi.waitFor(() => expect(screen.queryByRole('textbox')).toBeNull())
  })

  it('closes with やめる without saving', () => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')

    fireEvent.click(button('やめる'))

    expect(screen.queryByRole('textbox')).toBeNull()
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('コンと どんぐり')
    expect(onSave).not.toHaveBeenCalled()
  })

  it('closes with Esc without saving', () => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')

    fireEvent.keyDown(input(), { key: 'Escape' })

    expect(screen.queryByRole('textbox')).toBeNull()
    expect(onSave).not.toHaveBeenCalled()
  })

  it('stays open on Esc while choosing a kanji', () => {
    renderEditor()
    fireEvent.click(button('題名を変える'))

    fireEvent.keyDown(input(), { key: 'Escape', isComposing: true })

    expect(input()).toBeDefined()
  })

  it.each([
    ['only spaces', ' 　 '],
    ['empty', ''],
    ['the same title', 'コンと どんぐり'],
    ['the same title with spaces', ' コンと どんぐり '],
  ])('cannot save %s', (_name, value) => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type(value)

    expect(button('保存').disabled).toBe(true)
    fireEvent.submit(input())
    expect(onSave).not.toHaveBeenCalled()
  })

  it('cannot save a title that starts longer than 40 characters until it is shortened', () => {
    const { onSave } = renderEditor({ title: 'あ'.repeat(41) })
    fireEvent.click(button('題名を変える'))

    expect(input().value).toBe('あ'.repeat(41))
    expect(button('保存').disabled).toBe(true)
    fireEvent.submit(input())
    expect(onSave).not.toHaveBeenCalled()

    type('あ'.repeat(40))

    expect(button('保存').disabled).toBe(false)
  })

  it('can save 40 characters with spaces around them', () => {
    const { onSave } = renderEditor()
    fireEvent.click(button('題名を変える'))
    type(` ${'あ'.repeat(40)} `)

    expect(button('保存').disabled).toBe(false)
    fireEvent.click(button('保存'))
    expect(onSave).toHaveBeenCalledWith('あ'.repeat(40))
  })

  it('cannot be pressed while saving', async () => {
    let finish: () => void = () => undefined
    const { onSave } = renderEditor({
      onSave: () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    })
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')

    fireEvent.click(button('保存'))

    expect(input().disabled).toBe(true)
    expect(button('保存').disabled).toBe(true)
    expect(button('やめる').disabled).toBe(true)
    fireEvent.submit(input())
    expect(onSave).toHaveBeenCalledTimes(1)

    await act(async () => finish())
    expect(screen.queryByRole('textbox')).toBeNull()
  })

  it.each([
    ['409', new ApiError('PATCH /books/b1 failed: 409', 409), BUSY_MESSAGE],
    ['500', new ApiError('PATCH /books/b1 failed: 500', 500), FAILED_MESSAGE],
    ['no server', new TypeError('Failed to fetch'), FAILED_MESSAGE],
  ])('stays open and tells why on %s, then can try again', async (_name, failure, message) => {
    const { onSave } = renderEditor({
      onSave: vi.fn<(title: string) => Promise<void>>().mockRejectedValueOnce(failure),
    })
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')

    fireEvent.click(button('保存'))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toBe(message)
    expect(input().getAttribute('aria-describedby')).toBe(alert.id)
    expect(input().value).toBe('あめの ひの コン')
    expect(input().disabled).toBe(false)
    await vi.waitFor(() => expect(document.activeElement).toBe(input()))
    expect(button('保存').disabled).toBe(false)

    fireEvent.click(button('保存'))

    await vi.waitFor(() => expect(screen.queryByRole('textbox')).toBeNull())
    expect(onSave).toHaveBeenCalledTimes(2)
  })

  it('starts again from the title when opened again', () => {
    renderEditor()
    fireEvent.click(button('題名を変える'))
    type('あめの ひの コン')
    fireEvent.click(button('やめる'))

    fireEvent.click(button('題名を変える'))

    expect(input().value).toBe('コンと どんぐり')
  })
})
