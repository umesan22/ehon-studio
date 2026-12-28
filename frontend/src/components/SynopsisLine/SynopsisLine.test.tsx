import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/books'
import SynopsisLine from '@/components/SynopsisLine/SynopsisLine'

const LINE = 'コンが もりで どんぐりを みつける。'

function renderLine({
  line = LINE,
  disabled = false,
  readOnly = false,
  onSave = () => Promise.resolve(),
}: {
  line?: string
  disabled?: boolean
  readOnly?: boolean
  onSave?: (line: string) => Promise<void>
} = {}) {
  const saveMock = vi.fn<(line: string) => Promise<void>>(onSave)
  render(<SynopsisLine line={line} disabled={disabled} readOnly={readOnly} onSave={saveMock} />)
  return { onSave: saveMock }
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

function field(): HTMLTextAreaElement {
  return screen.getByRole('textbox', { name: 'あらすじ' }) as HTMLTextAreaElement
}

afterEach(() => {
  cleanup()
})

describe('SynopsisLine', () => {
  it('shows the line with a pencil button to edit it', () => {
    renderLine()

    expect(screen.getByRole('region', { name: 'あらすじ' })).toBeDefined()
    expect(screen.getByText(LINE)).toBeDefined()
    expect(button('あらすじを編集').textContent).toBe('')
    expect(screen.queryByRole('textbox')).toBeNull()
  })

  it('tells when the line is empty', () => {
    renderLine({ line: '' })

    expect(screen.getByText('まだありません')).toBeDefined()
  })

  it('cannot be opened when disabled', () => {
    renderLine({ disabled: true })

    expect(button('あらすじを編集').disabled).toBe(true)
  })

  it('has no pencil button when read only', () => {
    renderLine({ readOnly: true })

    expect(screen.getByText(LINE)).toBeDefined()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('opens a field with the line, the focus in it and a limit of 100 characters', () => {
    renderLine()

    fireEvent.click(button('あらすじを編集'))

    expect(field().value).toBe(LINE)
    expect(field().maxLength).toBe(100)
    expect(document.activeElement).toBe(field())
    expect(screen.getByText('保存しても、ページは作り直しません。下の作り直しから選んでください。')).toBeDefined()
  })

  it('saves the trimmed line and gives the focus back to the pencil button', async () => {
    const { onSave } = renderLine()

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(field(), { target: { value: '  コンが かわへ いく。 ' } })
    await act(async () => {
      fireEvent.click(button('保存'))
    })

    expect(onSave).toHaveBeenCalledExactlyOnceWith('コンが かわへ いく。')
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(document.activeElement).toBe(button('あらすじを編集'))
  })

  it('cannot save a line that is empty, unchanged or too long', () => {
    renderLine()

    fireEvent.click(button('あらすじを編集'))
    expect(button('保存').disabled).toBe(true)
    fireEvent.change(field(), { target: { value: ' ' } })
    expect(button('保存').disabled).toBe(true)
    fireEvent.change(field(), { target: { value: 'あ'.repeat(101) } })
    expect(button('保存').disabled).toBe(true)
    fireEvent.change(field(), { target: { value: 'あ'.repeat(100) } })
    expect(button('保存').disabled).toBe(false)
  })

  it('closes without saving on やめる and on Escape', () => {
    const { onSave } = renderLine()

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(field(), { target: { value: 'ちがう あらすじ' } })
    fireEvent.click(button('やめる'))
    expect(screen.queryByRole('textbox')).toBeNull()

    fireEvent.click(button('あらすじを編集'))
    expect(field().value).toBe(LINE)
    fireEvent.keyDown(field(), { key: 'Escape' })
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(onSave).not.toHaveBeenCalled()
  })

  it.each([
    [new ApiError('PUT failed: 409', 409), '作っている途中のページがあるのであらすじを変えられません'],
    [new Error('network'), 'あらすじを保存できませんでした。サーバーの状態を確かめてください'],
  ])('keeps the field open and tells why it was not saved (%s)', async (error, message) => {
    renderLine({ onSave: () => Promise.reject(error) })

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(field(), { target: { value: 'コンが かわへ いく。' } })
    await act(async () => {
      fireEvent.click(button('保存'))
    })

    expect(screen.getByRole('alert').textContent).toBe(message)
    expect(field().value).toBe('コンが かわへ いく。')
    expect(field().getAttribute('aria-describedby')).toBe(screen.getByRole('alert').id)
  })

  it('tells when the field is opened and closed', async () => {
    const onEditingChange = vi.fn<(editing: boolean) => void>()
    render(
      <SynopsisLine line={LINE} disabled={false} onSave={() => Promise.resolve()} onEditingChange={onEditingChange} />,
    )

    fireEvent.click(button('あらすじを編集'))
    expect(onEditingChange.mock.calls).toEqual([[true]])
    fireEvent.click(button('やめる'))
    expect(onEditingChange.mock.calls).toEqual([[true], [false]])

    fireEvent.click(button('あらすじを編集'))
    fireEvent.keyDown(field(), { key: 'Escape' })
    expect(onEditingChange.mock.calls).toEqual([[true], [false], [true], [false]])

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(field(), { target: { value: 'コンが かわへ いく。' } })
    await act(async () => {
      fireEvent.click(button('保存'))
    })
    expect(onEditingChange.mock.calls).toEqual([[true], [false], [true], [false], [true], [false]])
  })

  it('cannot save while disabled, but can be closed', () => {
    const onSave = vi.fn<(line: string) => Promise<void>>(() => Promise.resolve())
    const { rerender } = render(<SynopsisLine line={LINE} disabled={false} onSave={onSave} />)

    fireEvent.click(button('あらすじを編集'))
    fireEvent.change(field(), { target: { value: 'コンが かわへ いく。' } })
    expect(button('保存').disabled).toBe(false)

    rerender(<SynopsisLine line={LINE} disabled onSave={onSave} />)

    expect(button('保存').disabled).toBe(true)
    expect(button('やめる').disabled).toBe(false)
    fireEvent.click(button('やめる'))
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(onSave).not.toHaveBeenCalled()
  })
})
