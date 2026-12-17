import { type FormEvent, useState } from 'react'
import { entryError, trimEntry, upsertEntry } from '@/dictionary'
import type { DictionaryEntry } from '@/types'
import styles from '@/components/DictionaryEditor/DictionaryEditor.module.scss'

const SAVE_FAILED_MESSAGE = '保存できませんでした。サーバーの状態を確かめてください'

const EMPTY: DictionaryEntry = { surface: '', kana: '', note: '' }

type Props = {
  entries: DictionaryEntry[]
  onSave: (entries: DictionaryEntry[]) => Promise<void>
}

type Editing = {
  index: number
  draft: DictionaryEntry
}

/** Replace the entry at index. When the new surface is already another entry's, that one is overwritten. */
function replaceEntry(entries: DictionaryEntry[], index: number, entry: DictionaryEntry): DictionaryEntry[] {
  const rest = entries.filter((_, i) => i !== index)
  if (rest.some((item) => item.surface === entry.surface)) return upsertEntry(rest, entry)
  return [...rest.slice(0, index), entry, ...rest.slice(index)]
}

function EntryFields({
  entry,
  idPrefix,
  disabled,
  onChange,
}: {
  entry: DictionaryEntry
  idPrefix: string
  disabled: boolean
  onChange: (entry: DictionaryEntry) => void
}) {
  const fields: { key: keyof DictionaryEntry; label: string; placeholder: string }[] = [
    { key: 'surface', label: '表記', placeholder: '子狐' },
    { key: 'kana', label: '読み', placeholder: 'こぎつね' },
    { key: 'note', label: 'メモ', placeholder: 'お話に出てくる動物' },
  ]
  return (
    <>
      {fields.map(({ key, label, placeholder }) => (
        <div key={key} className={styles.field}>
          <label htmlFor={`${idPrefix}-${key}`}>{label}</label>
          <input
            id={`${idPrefix}-${key}`}
            type="text"
            value={entry[key]}
            placeholder={placeholder}
            disabled={disabled}
            onChange={(event) => onChange({ ...entry, [key]: event.target.value })}
          />
        </div>
      ))}
    </>
  )
}

function DictionaryEditor({ entries, onSave }: Props) {
  const [draft, setDraft] = useState<DictionaryEntry>(EMPTY)
  const [editing, setEditing] = useState<Editing | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function save(next: DictionaryEntry[]): Promise<boolean> {
    setSaving(true)
    setError(null)
    try {
      await onSave(next)
      return true
    } catch {
      setError(SAVE_FAILED_MESSAGE)
      return false
    } finally {
      setSaving(false)
    }
  }

  async function handleAdd(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const entry = trimEntry(draft)
    const message = entryError(entry)
    if (message) {
      setError(message)
      return
    }
    if (await save(upsertEntry(entries, entry))) setDraft(EMPTY)
  }

  async function handleEdit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (!editing) return
    const entry = trimEntry(editing.draft)
    const message = entryError(entry)
    if (message) {
      setError(message)
      return
    }
    if (await save(replaceEntry(entries, editing.index, entry))) setEditing(null)
  }

  async function handleDelete(index: number): Promise<void> {
    await save(entries.filter((_, i) => i !== index))
  }

  function cancelEdit(): void {
    setError(null)
    setEditing(null)
  }

  function startEdit(index: number): void {
    setError(null)
    setEditing({ index, draft: entries[index] })
  }

  return (
    <div className={styles.editor}>
      {/* noValidate: the checks show our own messages instead of the browser's. */}
      <form className={styles.add} aria-label="ことばを追加" onSubmit={handleAdd} noValidate>
        <EntryFields entry={draft} idPrefix="new" disabled={saving} onChange={setDraft} />
        <button type="submit" className={styles.primary} disabled={saving}>
          追加
        </button>
      </form>

      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}

      {entries.length === 0 ? (
        <p className={styles.empty}>まだ登録したことばはありません</p>
      ) : (
        <ul className={styles.list} aria-label="登録したことば">
          {entries.map((entry, index) =>
            editing?.index === index ? (
              <li key={entry.surface}>
                <form
                  className={styles.edit}
                  aria-label={`「${entry.surface}」を編集`}
                  onSubmit={handleEdit}
                  noValidate
                >
                  <EntryFields
                    entry={editing.draft}
                    idPrefix={`edit-${index}`}
                    disabled={saving}
                    onChange={(next) => setEditing({ index, draft: next })}
                  />
                  <div className={styles.actions}>
                    <button type="submit" className={styles.primary} disabled={saving}>
                      保存
                    </button>
                    <button type="button" disabled={saving} onClick={cancelEdit}>
                      やめる
                    </button>
                  </div>
                </form>
              </li>
            ) : (
              <li key={entry.surface} className={styles.entry}>
                <span className={styles.surface}>{entry.surface}</span>
                <span className={styles.kana}>{entry.kana}</span>
                <span className={styles.note}>{entry.note}</span>
                <div className={styles.actions}>
                  <button
                    type="button"
                    aria-label={`「${entry.surface}」を編集`}
                    disabled={saving || editing !== null}
                    onClick={() => startEdit(index)}
                  >
                    編集
                  </button>
                  <button
                    type="button"
                    aria-label={`「${entry.surface}」を削除`}
                    disabled={saving || editing !== null}
                    onClick={() => void handleDelete(index)}
                  >
                    削除
                  </button>
                </div>
              </li>
            ),
          )}
        </ul>
      )}
    </div>
  )
}

export default DictionaryEditor
