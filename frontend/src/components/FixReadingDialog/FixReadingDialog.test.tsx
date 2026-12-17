import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { API_BASE } from '@/api/client'
import FixReadingDialog from '@/components/FixReadingDialog/FixReadingDialog'
import type { DictionaryEntry } from '@/types'

const DICTIONARY_URL = `${API_BASE}/books/b1/dictionary`

type Call = { method: string; url: string; body: unknown }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function fakeServer(entries: DictionaryEntry[], putStatus = 200): Call[] {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(async (input, init) => {
      const method = init?.method ?? 'GET'
      const body: unknown = init?.body ? JSON.parse(init.body as string) : null
      calls.push({ method, url: String(input), body })
      if (method === 'PUT') return json(body, putStatus)
      return json(entries)
    }),
  )
  return calls
}

function renderDialog(word = '子狐', hasAudio = true) {
  const onClose = vi.fn<() => void>()
  const onSaved = vi.fn<() => void>()
  render(<FixReadingDialog bookId="b1" word={word} hasAudio={hasAudio} onClose={onClose} onSaved={onSaved} />)
  return { onClose, onSaved }
}

function input(label: string): HTMLInputElement {
  return screen.getByLabelText(label) as HTMLInputElement
}

function submit(kana: string, surface?: string): void {
  if (surface !== undefined) fireEvent.change(input('表記'), { target: { value: surface } })
  fireEvent.change(input('読み'), { target: { value: kana } })
  fireEvent.click(screen.getByRole('button', { name: '保存して作り直す' }))
}

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true
  }
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('FixReadingDialog', () => {
  it('opens as a dialog with the word filled in', () => {
    renderDialog()

    expect(screen.getByRole('dialog', { name: '読みを直す' })).toBeDefined()
    expect(input('表記').value).toBe('子狐')
    expect(input('読み').value).toBe('')
    expect(document.activeElement).toBe(input('読み'))
  })

  it('tells what is made again', () => {
    renderDialog('子狐', true)
    expect(screen.getByText(/文字と読み上げを作り直します/)).toBeDefined()
    cleanup()

    renderDialog('子狐', false)
    expect(screen.getByText(/、文字を作り直します/)).toBeDefined()
  })

  it('reads the book dictionary, adds the entry and writes it back', async () => {
    const existing: DictionaryEntry = { surface: '森', kana: 'もり', note: '' }
    const calls = fakeServer([existing])
    const { onSaved } = renderDialog()

    submit(' こぎつね ')

    await vi.waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(calls).toEqual([
      { method: 'GET', url: DICTIONARY_URL, body: null },
      { method: 'PUT', url: DICTIONARY_URL, body: [existing, { surface: '子狐', kana: 'こぎつね', note: '' }] },
    ])
  })

  it('overwrites the same surface and keeps its note', async () => {
    const calls = fakeServer([
      { surface: '子狐', kana: 'こきつね', note: 'お話に出てくる動物' },
      { surface: '森', kana: 'もり', note: '' },
    ])
    const { onSaved } = renderDialog()

    submit('コギツネ')

    await vi.waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(calls.at(-1)?.body).toEqual([
      { surface: '子狐', kana: 'コギツネ', note: 'お話に出てくる動物' },
      { surface: '森', kana: 'もり', note: '' },
    ])
  })

  it('registers the surface as edited', async () => {
    const calls = fakeServer([])
    const { onSaved } = renderDialog('狐')

    submit('こぎつね', '子狐')

    await vi.waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(calls.at(-1)?.body).toEqual([{ surface: '子狐', kana: 'こぎつね', note: '' }])
  })

  it('checks the reading before calling the server', () => {
    const calls = fakeServer([])
    const { onSaved } = renderDialog()

    submit('kogitsune')

    expect(screen.getByRole('alert').textContent).toBe('読みはひらがなかカタカナで入力してください')
    expect(calls).toEqual([])
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('asks for the surface', () => {
    const calls = fakeServer([])
    renderDialog()

    submit('こぎつね', '')

    expect(screen.getByRole('alert').textContent).toBe('表記を入力してください')
    expect(calls).toEqual([])
  })

  it('shows an error and stays open when the dictionary cannot be saved', async () => {
    fakeServer([], 500)
    const { onSaved, onClose } = renderDialog()

    submit('こぎつね')

    expect((await screen.findByRole('alert')).textContent).toBe(
      '辞書に登録できませんでした。サーバーの状態を確かめてください',
    )
    expect(input('読み').value).toBe('こぎつね')
    expect((screen.getByRole('button', { name: '保存して作り直す' }) as HTMLButtonElement).disabled).toBe(false)
    expect(onSaved).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('closes with やめる and with Esc', () => {
    const calls = fakeServer([])
    const { onClose } = renderDialog()

    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))
    expect(onClose).toHaveBeenCalledTimes(1)

    fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
    expect(onClose).toHaveBeenCalledTimes(2)
    expect(calls).toEqual([])
  })

  it('tells the parent when the browser closes it', () => {
    const calls = fakeServer([])
    const { onClose } = renderDialog()

    fireEvent(screen.getByRole('dialog'), new Event('close'))

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(calls).toEqual([])
  })

  it('is removed when closed while saving, and a failed save afterwards changes nothing', async () => {
    let failPut: (response: Response) => void = () => {}
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async (_input, init) => {
        if (init?.method !== 'PUT') return json([])
        return new Promise<Response>((resolve) => {
          failPut = resolve
        })
      }),
    )
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    const onSaved = vi.fn<() => void>()
    // Removes the dialog as PageView does.
    const onClose = vi.fn<() => void>(() => unmount())
    const { unmount } = render(
      <FixReadingDialog bookId="b1" word="子狐" hasAudio onClose={onClose} onSaved={onSaved} />,
    )

    submit('こぎつね')
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    fireEvent(screen.getByRole('dialog'), new Event('close'))
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog')).toBeNull()

    failPut(json({}, 500))
    // Lets the failed save finish.
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(onSaved).not.toHaveBeenCalled()
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(consoleError).not.toHaveBeenCalled()
    consoleError.mockRestore()
  })
})
