import { type FormEvent, useEffect, useId, useRef, useState } from 'react'
import { getBookDictionary, putBookDictionary } from '@/api/dictionary'
import { entryError, trimEntry, upsertEntry } from '@/dictionary'
import styles from '@/components/FixReadingDialog/FixReadingDialog.module.scss'

const SAVE_FAILED_MESSAGE = '辞書に登録できませんでした。サーバーの状態を確かめてください'

type Props = {
  bookId: string
  word: string
  hasAudio: boolean
  onClose: () => void
  // Called after the reading is in the book's dictionary.
  onSaved: () => void
}

function FixReadingDialog({ bookId, word, hasAudio, onClose, onSaved }: Props) {
  const id = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const kanaRef = useRef<HTMLInputElement>(null)
  const [surface, setSurface] = useState(word)
  const [kana, setKana] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
    // The surface is already filled in, so the reading is what to type. After showModal,
    // which moves the focus to the first field.
    kanaRef.current?.focus()
  }, [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const entry = trimEntry({ surface, kana, note: '' })
    const message = entryError(entry)
    if (message) {
      setError(message)
      return
    }
    setSaving(true)
    setError(null)
    try {
      // Read just before writing, so entries added elsewhere are kept.
      const entries = await getBookDictionary(bookId)
      const existing = entries.find((item) => item.surface === entry.surface)
      await putBookDictionary(bookId, upsertEntry(entries, { ...entry, note: existing?.note ?? '' }))
    } catch {
      setError(SAVE_FAILED_MESSAGE)
      setSaving(false)
      return
    }
    onSaved()
  }

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby={`${id}-title`}
      // Esc closes the dialog: the parent removes it.
      onCancel={(event) => {
        event.preventDefault()
        if (!saving) onClose()
      }}
      // The browser can close it anyway, as Chrome does on a second Esc while saving:
      // the parent must still remove it, or it stays without a way to open it again.
      onClose={onClose}
    >
      <form className={styles.form} onSubmit={handleSubmit} noValidate>
        <h3 id={`${id}-title`}>読みを直す</h3>
        <p className={styles.hint}>
          この絵本の辞書に登録して、{hasAudio ? '文字と読み上げ' : '文字'}を作り直します。絵はそのままです
        </p>
        <div className={styles.field}>
          <label htmlFor={`${id}-surface`}>表記</label>
          <input
            id={`${id}-surface`}
            type="text"
            value={surface}
            disabled={saving}
            onChange={(event) => setSurface(event.target.value)}
          />
        </div>
        <div className={styles.field}>
          <label htmlFor={`${id}-kana`}>読み</label>
          <input
            id={`${id}-kana`}
            type="text"
            value={kana}
            placeholder="ひらがなかカタカナ"
            ref={kanaRef}
            disabled={saving}
            onChange={(event) => setKana(event.target.value)}
          />
        </div>
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
        <div className={styles.actions}>
          <button type="submit" className={styles.save} disabled={saving}>
            保存して作り直す
          </button>
          <button type="button" disabled={saving} onClick={onClose}>
            やめる
          </button>
        </div>
      </form>
    </dialog>
  )
}

export default FixReadingDialog
