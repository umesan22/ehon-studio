import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/books'
import DeleteBookDialog from '@/components/DeleteBookDialog/DeleteBookDialog'

const BUSY_MESSAGE = '作っている途中のページがあるので削除できません'
const FAILED_MESSAGE = '絵本を削除できませんでした。サーバーの状態を確かめてください'

function renderDialog(onDelete: () => Promise<void> = () => Promise.resolve()) {
  const onClose = vi.fn<() => void>()
  const deleteMock = vi.fn<() => Promise<void>>(onDelete)
  render(<DeleteBookDialog title="コンと どんぐり" onDelete={deleteMock} onClose={onClose} />)
  return { onClose, onDelete: deleteMock }
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

function pressEscape(): void {
  // jsdom does not turn Esc into a cancel event, so fire the one the browser would.
  fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
}

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true
  }
})

afterEach(() => {
  cleanup()
})

describe('DeleteBookDialog', () => {
  it('asks before deleting the book, with the focus on やめる', () => {
    renderDialog()

    const dialog = screen.getByRole('dialog', { name: '絵本を削除しますか？' })
    expect(dialog.getAttribute('aria-describedby')).toBe(
      screen.getByText('『コンと どんぐり』を削除します。絵、文字、読み上げのファイルもすべて消え、元に戻せません。')
        .id,
    )
    expect(document.activeElement).toBe(button('やめる'))
  })

  it('closes with やめる without deleting', () => {
    const { onClose, onDelete } = renderDialog()

    fireEvent.click(button('やめる'))

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onDelete).not.toHaveBeenCalled()
  })

  it('closes with Esc without deleting', () => {
    const { onClose, onDelete } = renderDialog()

    pressEscape()

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onDelete).not.toHaveBeenCalled()
  })

  it('cannot be closed nor pressed while deleting', async () => {
    let finish: () => void = () => undefined
    const { onClose, onDelete } = renderDialog(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )

    fireEvent.click(button('削除する'))

    expect(onDelete).toHaveBeenCalledTimes(1)
    expect(button('削除する').disabled).toBe(true)
    expect(button('やめる').disabled).toBe(true)
    pressEscape()
    expect(onClose).not.toHaveBeenCalled()

    await act(async () => finish())
    expect(onClose).not.toHaveBeenCalled()
  })

  it('says pages are being made when the server answers 409, and can try again', async () => {
    const { onDelete } = renderDialog(() => Promise.reject(new ApiError('DELETE /books/b1 failed: 409', 409)))

    fireEvent.click(button('削除する'))

    expect((await screen.findByRole('alert')).textContent).toBe(BUSY_MESSAGE)
    expect(button('削除する').disabled).toBe(false)
    expect(button('やめる').disabled).toBe(false)
    fireEvent.click(button('削除する'))
    expect(onDelete).toHaveBeenCalledTimes(2)
  })

  it.each([
    ['500', new ApiError('DELETE /books/b1 failed: 500', 500)],
    ['a network failure', new TypeError('Failed to fetch')],
  ])('says the book could not be deleted on %s, and can try again', async (_name, error) => {
    const { onDelete } = renderDialog(() => Promise.reject(error))

    fireEvent.click(button('削除する'))

    expect((await screen.findByRole('alert')).textContent).toBe(FAILED_MESSAGE)
    expect(button('削除する').disabled).toBe(false)
    fireEvent.click(button('削除する'))
    expect(onDelete).toHaveBeenCalledTimes(2)
  })
})
