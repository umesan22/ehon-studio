import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '@/api/books'
import styles from '@/components/DeleteBookDialog/DeleteBookDialog.module.scss'

const BUSY_MESSAGE = '作っている途中のページがあるので削除できません'
const FAILED_MESSAGE = '絵本を削除できませんでした。サーバーの状態を確かめてください'

type Props = {
  title: string
  onDelete: () => Promise<void>
  onClose: () => void
}

function errorMessage(error: unknown): string {
  return error instanceof ApiError && error.status === 409 ? BUSY_MESSAGE : FAILED_MESSAGE
}

function DeleteBookDialog({ title, onDelete, onClose }: Props) {
  const id = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
    // Deleting cannot be undone, so the safe choice has the focus. After showModal,
    // which moves the focus to the first button.
    cancelRef.current?.focus()
  }, [])

  async function handleDelete(): Promise<void> {
    setDeleting(true)
    setError(null)
    try {
      await onDelete()
    } catch (caught) {
      setError(errorMessage(caught))
      setDeleting(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-body`}
      onCancel={(event) => {
        event.preventDefault()
        if (!deleting) onClose()
      }}
      // The browser can close it anyway, as Chrome does on a second Esc:
      // the parent must still remove it, or it stays without a way to open it again.
      onClose={onClose}
    >
      <div className={styles.content}>
        <h3 id={`${id}-title`}>絵本を削除しますか？</h3>
        <p id={`${id}-body`} className={styles.body}>
          『{title}』を削除します。絵、文字、読み上げのファイルもすべて消え、元に戻せません。
        </p>
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
        <div className={styles.actions}>
          <button type="button" className={styles.delete} disabled={deleting} onClick={() => void handleDelete()}>
            削除する
          </button>
          <button type="button" ref={cancelRef} disabled={deleting} onClick={onClose}>
            やめる
          </button>
        </div>
      </div>
    </dialog>
  )
}

export default DeleteBookDialog
