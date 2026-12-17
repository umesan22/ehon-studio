import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { ApiError } from '@/api/books'
import styles from '@/components/TitleEditor/TitleEditor.module.scss'

const BUSY_MESSAGE = '作っている途中のページがあるので題名を変えられません'
const FAILED_MESSAGE = '題名を保存できませんでした。サーバーの状態を確かめてください'
// The same limit as the server.
const MAX_LENGTH = 40

type Props = {
  title: string
  disabled: boolean
  onSave: (title: string) => Promise<void>
}

function errorMessage(error: unknown): string {
  return error instanceof ApiError && error.status === 409 ? BUSY_MESSAGE : FAILED_MESSAGE
}

function PencilIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
      <path
        d="M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17v3ZM13.5 8.5l2 2"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function TitleEditor({ title, disabled, onSave }: Props) {
  const errorId = useId()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const editButtonRef = useRef<HTMLButtonElement>(null)
  // Set when the input is closed, so the focus goes back to the button that opened it.
  const closedRef = useRef(false)

  // The input loses the focus while it is disabled for saving, so it gets it back after a failure.
  useEffect(() => {
    if (editing) {
      if (!saving) inputRef.current?.focus()
    } else if (closedRef.current) {
      closedRef.current = false
      editButtonRef.current?.focus()
    }
  }, [editing, saving])

  const trimmed = draft.trim()
  // A title that starts longer than the limit is not cut by maxLength. Counted in code points, as the server does.
  const canSave = !saving && trimmed !== '' && trimmed !== title && [...trimmed].length <= MAX_LENGTH

  function open(): void {
    setDraft(title)
    setError(null)
    setEditing(true)
  }

  function close(): void {
    closedRef.current = true
    setEditing(false)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (!canSave) return
    setSaving(true)
    setError(null)
    try {
      await onSave(trimmed)
      close()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSaving(false)
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    // Esc while choosing a kanji only closes the IME's list.
    if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
      event.preventDefault()
      close()
    }
  }

  if (!editing) {
    return (
      <div className={styles.editor}>
        <div className={styles.row}>
          <h2 className={styles.title}>{title}</h2>
          <button
            type="button"
            ref={editButtonRef}
            className={styles.editButton}
            aria-label="題名を変える"
            title="題名を変える"
            disabled={disabled}
            onClick={open}
          >
            <PencilIcon />
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className={styles.editor}>
      <form className={styles.edit} onSubmit={(event) => void handleSubmit(event)}>
        <input
          ref={inputRef}
          type="text"
          aria-label="題名"
          aria-describedby={error ? errorId : undefined}
          maxLength={MAX_LENGTH}
          value={draft}
          disabled={saving}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <div className={styles.editActions}>
          <button type="submit" className={styles.save} disabled={!canSave}>
            保存
          </button>
          <button type="button" disabled={saving} onClick={close}>
            やめる
          </button>
        </div>
      </form>
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

export default TitleEditor
