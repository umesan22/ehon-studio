import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { ApiError } from '@/api/books'
import { MAX_SYNOPSIS_LINE, oneLineInField } from '@/synopsis'
import styles from '@/components/SynopsisLine/SynopsisLine.module.scss'

const BUSY_MESSAGE = '作っている途中のページがあるのであらすじを変えられません'
const FAILED_MESSAGE = 'あらすじを保存できませんでした。サーバーの状態を確かめてください'

type Props = {
  line: string
  disabled: boolean
  // No pencil button: the sample books.
  readOnly?: boolean
  onSave: (line: string) => Promise<void>
  // Told true when the field is opened and false when it is closed.
  onEditingChange?: (editing: boolean) => void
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

// The synopsis line of one page, and its editing. Saving it does not make the page again.
function SynopsisLine({ line, disabled, readOnly = false, onSave, onEditingChange }: Props) {
  const labelId = useId()
  const errorId = useId()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fieldRef = useRef<HTMLTextAreaElement>(null)
  const editButtonRef = useRef<HTMLButtonElement>(null)
  // Set when the field is closed, so the focus goes back to the button that opened it.
  const closedRef = useRef(false)

  // The field loses the focus while it is disabled for saving, so it gets it back after a failure.
  useEffect(() => {
    if (editing) {
      if (!saving) fieldRef.current?.focus()
    } else if (closedRef.current) {
      closedRef.current = false
      editButtonRef.current?.focus()
    }
  }, [editing, saving])

  const trimmed = draft.trim()
  // A line that starts longer than the limit is not cut by maxLength. Counted in code points, as the server does.
  // Not while disabled: a job of the page has started, so the server would answer 409.
  const canSave = !disabled && !saving && trimmed !== '' && trimmed !== line && [...trimmed].length <= MAX_SYNOPSIS_LINE

  function open(): void {
    setDraft(line)
    setError(null)
    setEditing(true)
    onEditingChange?.(true)
  }

  function close(): void {
    closedRef.current = true
    setEditing(false)
    onEditingChange?.(false)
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

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    // Esc while choosing a kanji only closes the IME's list.
    if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
      event.preventDefault()
      close()
    }
  }

  return (
    <section className={styles.synopsis} aria-labelledby={labelId}>
      <h3 id={labelId} className={styles.label}>
        あらすじ
      </h3>
      {editing ? (
        <form className={styles.edit} onSubmit={(event) => void handleSubmit(event)}>
          <textarea
            ref={fieldRef}
            aria-labelledby={labelId}
            aria-describedby={error ? errorId : undefined}
            rows={2}
            maxLength={MAX_SYNOPSIS_LINE}
            value={draft}
            disabled={saving}
            onChange={(event) => setDraft(oneLineInField(event.target))}
            onKeyDown={handleKeyDown}
          />
          <p className={styles.note}>保存しても、ページは作り直しません。下の作り直しから選んでください。</p>
          <div className={styles.editActions}>
            <button type="submit" className={styles.save} disabled={!canSave}>
              保存
            </button>
            <button type="button" disabled={saving} onClick={close}>
              やめる
            </button>
          </div>
        </form>
      ) : (
        <div className={styles.row}>
          <p className={styles.line}>{line || 'まだありません'}</p>
          {!readOnly && (
            <button
              type="button"
              ref={editButtonRef}
              className={styles.editButton}
              aria-label="あらすじを編集"
              title="あらすじを編集"
              disabled={disabled}
              onClick={open}
            >
              <PencilIcon />
            </button>
          )}
        </div>
      )}
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          {error}
        </p>
      )}
    </section>
  )
}

export default SynopsisLine
