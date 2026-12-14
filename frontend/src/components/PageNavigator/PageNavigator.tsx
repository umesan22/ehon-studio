import { useState } from 'react'
import { addPage } from '../../api/books'
import styles from './PageNavigator.module.scss'

// Mirrors MAX_PAGES in backend/ehon/pipeline/book.py.
export const MAX_PAGES = 12

const ADD_FAILED_MESSAGE = '次のページを作れませんでした。サーバーの状態を確かめてください'

export type StartedPage = {
  jobId: string
  pageIndex: number
}

type Props = {
  bookId: string
  current: number
  total: number
  // A page is being made: the next one waits until it is done.
  making: boolean
  onMove: (page: number) => void
  onAdded: (started: StartedPage) => void
}

function PageNavigator({ bookId, current, total, making, onMove, onAdded }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const full = total >= MAX_PAGES

  async function handleAdd(): Promise<void> {
    setBusy(true)
    setError(null)
    try {
      const { job_id, page_index } = await addPage(bookId)
      onAdded({ jobId: job_id, pageIndex: page_index })
    } catch {
      setError(ADD_FAILED_MESSAGE)
    } finally {
      setBusy(false)
    }
  }

  return (
    <nav className={styles.navigator} aria-label="ページ送り">
      <div className={styles.moves}>
        <button type="button" disabled={current <= 1} onClick={() => onMove(current - 1)}>
          前へ
        </button>
        <p className={styles.count} aria-live="polite">
          {Math.min(current, total)} / {total}
        </p>
        <button type="button" disabled={current >= total} onClick={() => onMove(current + 1)}>
          次へ
        </button>
      </div>
      <button
        type="button"
        className={styles.add}
        disabled={busy || making || full}
        onClick={() => void handleAdd()}
      >
        次のページを作る
      </button>
      {full && <p className={styles.note}>1冊は{MAX_PAGES}ページまでです</p>}
      {making && !full && <p className={styles.note}>いまのページができあがると、次のページを作れます</p>}
      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}
    </nav>
  )
}

export default PageNavigator
