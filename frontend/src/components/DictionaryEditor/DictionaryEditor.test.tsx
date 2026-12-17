import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import DictionaryEditor from '@/components/DictionaryEditor/DictionaryEditor'
import type { DictionaryEntry } from '@/types'

const ENTRIES: DictionaryEntry[] = [
  { surface: '子狐', kana: 'こぎつね', note: 'お話に出てくる動物' },
  { surface: '森', kana: 'もり', note: '' },
]

type OnSave = (entries: DictionaryEntry[]) => Promise<void>

afterEach(() => {
  cleanup()
})

function renderEditor(entries: DictionaryEntry[] = ENTRIES, onSave = vi.fn<OnSave>().mockResolvedValue()) {
  render(<DictionaryEditor entries={entries} onSave={onSave} />)
  return onSave
}

function addForm(): HTMLElement {
  return screen.getByRole('form', { name: 'ことばを追加' })
}

function fill(form: HTMLElement, values: Partial<DictionaryEntry>): void {
  const labels: Record<keyof DictionaryEntry, string> = { surface: '表記', kana: '読み', note: 'メモ' }
  for (const [key, value] of Object.entries(values)) {
    fireEvent.change(within(form).getByLabelText(labels[key as keyof DictionaryEntry]), { target: { value } })
  }
}

function input(form: HTMLElement, label: string): HTMLInputElement {
  return within(form).getByLabelText(label) as HTMLInputElement
}

describe('DictionaryEditor', () => {
  it('lists the entries', () => {
    renderEditor()

    const items = within(screen.getByRole('list', { name: '登録したことば' })).getAllByRole('listitem')
    expect(items.map((item) => item.textContent)).toEqual(['子狐こぎつねお話に出てくる動物編集削除', '森もり編集削除'])
  })

  it('says so when nothing is registered', () => {
    renderEditor([])

    expect(screen.getByText('まだ登録したことばはありません')).toBeDefined()
  })

  it('adds an entry with trimmed values and clears the form', async () => {
    const onSave = renderEditor()

    fill(addForm(), { surface: ' 太郎 ', kana: 'たろう', note: 'ともだち' })
    fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

    await vi.waitFor(() => expect(input(addForm(), '表記').value).toBe(''))
    expect(onSave).toHaveBeenCalledWith([...ENTRIES, { surface: '太郎', kana: 'たろう', note: 'ともだち' }])
  })

  it.each(['こぎつね', 'コギツネ', 'ケーキ', 'りゅうのすけ', 'ヴァイオリン'])(
    'accepts the reading %s',
    async (kana) => {
      const onSave = renderEditor([])

      fill(addForm(), { surface: '語', kana })
      fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

      await vi.waitFor(() => expect(onSave).toHaveBeenCalledWith([{ surface: '語', kana, note: '' }]))
      expect(screen.queryByRole('alert')).toBeNull()
    },
  )

  it.each(['', 'kogitsune', '子狐', 'こぎ つね', 'こぎつね1', 'ｺｷﾞﾂﾈ', 'こぎつね〜'])(
    'rejects the reading "%s"',
    (kana) => {
      const onSave = renderEditor()

      fill(addForm(), { surface: '子狐', kana })
      fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

      expect(screen.getByRole('alert').textContent).toBe('読みはひらがなかカタカナで入力してください')
      expect(onSave).not.toHaveBeenCalled()
      expect(input(addForm(), '読み').value).toBe(kana)
    },
  )

  it('asks for the surface', () => {
    const onSave = renderEditor()

    fill(addForm(), { surface: '  ', kana: 'こぎつね' })
    fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

    expect(screen.getByRole('alert').textContent).toBe('表記を入力してください')
    expect(onSave).not.toHaveBeenCalled()
  })

  it('overwrites the entry with the same surface in its place', async () => {
    const onSave = renderEditor()

    fill(addForm(), { surface: '子狐', kana: 'コギツネ', note: '' })
    fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

    await vi.waitFor(() => expect(onSave).toHaveBeenCalledTimes(1))
    expect(onSave).toHaveBeenCalledWith([{ surface: '子狐', kana: 'コギツネ', note: '' }, ENTRIES[1]])
  })

  it('edits an entry', async () => {
    const onSave = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を編集' }))
    const form = screen.getByRole('form', { name: '「子狐」を編集' })
    expect(input(form, '読み').value).toBe('こぎつね')
    fill(form, { kana: 'こぎつねくん', note: '' })
    fireEvent.click(within(form).getByRole('button', { name: '保存' }))

    await vi.waitFor(() => expect(screen.queryByRole('form', { name: '「子狐」を編集' })).toBeNull())
    expect(onSave).toHaveBeenCalledWith([{ surface: '子狐', kana: 'こぎつねくん', note: '' }, ENTRIES[1]])
  })

  it('overwrites another entry when the edit takes its surface', async () => {
    const onSave = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を編集' }))
    fill(screen.getByRole('form', { name: '「子狐」を編集' }), { surface: '森', kana: 'しん' })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))

    await vi.waitFor(() => expect(onSave).toHaveBeenCalledTimes(1))
    expect(onSave).toHaveBeenCalledWith([{ surface: '森', kana: 'しん', note: 'お話に出てくる動物' }])
  })

  it('checks the reading of an edit', () => {
    const onSave = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を編集' }))
    fill(screen.getByRole('form', { name: '「子狐」を編集' }), { kana: 'kogitsune' })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))

    expect(screen.getByRole('alert').textContent).toBe('読みはひらがなかカタカナで入力してください')
    expect(onSave).not.toHaveBeenCalled()
  })

  it('clears the error when an edit is cancelled', () => {
    renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を編集' }))
    fill(screen.getByRole('form', { name: '「子狐」を編集' }), { kana: 'kogitsune' })
    fireEvent.click(screen.getByRole('button', { name: '保存' }))
    expect(screen.getByRole('alert')).toBeDefined()

    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))

    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('cancels an edit', () => {
    const onSave = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を編集' }))
    fireEvent.click(screen.getByRole('button', { name: 'やめる' }))

    expect(screen.queryByRole('form', { name: '「子狐」を編集' })).toBeNull()
    expect(onSave).not.toHaveBeenCalled()
  })

  it('deletes an entry', async () => {
    const onSave = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: '「子狐」を削除' }))

    await vi.waitFor(() => expect(onSave).toHaveBeenCalledWith([ENTRIES[1]]))
  })

  it('keeps the form and shows an error when saving fails', async () => {
    const onSave = renderEditor(ENTRIES, vi.fn<OnSave>().mockRejectedValue(new Error('500')))

    fill(addForm(), { surface: '太郎', kana: 'たろう' })
    fireEvent.click(within(addForm()).getByRole('button', { name: '追加' }))

    expect((await screen.findByRole('alert')).textContent).toBe(
      '保存できませんでした。サーバーの状態を確かめてください',
    )
    expect(input(addForm(), '表記').value).toBe('太郎')
    expect(onSave).toHaveBeenCalledTimes(1)
  })
})
