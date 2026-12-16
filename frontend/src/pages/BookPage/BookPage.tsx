import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useParams } from 'react-router'
import { getBook } from '../../api/books'
import PageNavigator from '../../components/PageNavigator/PageNavigator'
import PageView from '../../components/PageView/PageView'
import ProgressPanel from '../../components/ProgressPanel/ProgressPanel'
import type { Book, PageStatus } from '../../types'
import styles from './BookPage.module.scss'

export type BookPageState = {
  jobId: string
}

function isBookPageState(value: unknown): value is BookPageState {
  if (typeof value !== 'object' || value === null) return false
  return typeof (value as Record<string, unknown>).jobId === 'string'
}

function isMaking(status: PageStatus): boolean {
  return status === 'pending' || status === 'running'
}

function BookPage() {
  const { id = '' } = useParams()
  const location = useLocation()
  const started = isBookPageState(location.state) ? location.state : null
  const [current, setCurrent] = useState(1)
  const [book, setBook] = useState<Book | null>(null)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const sectionRef = useRef<HTMLElement>(null)

  const reload = useCallback(() => setRevision((r) => r + 1), [])

  const total = book?.pages.length ?? 0
  const shown = Math.min(Math.max(current, 1), total)

  // Hidden pages stay mounted, so their audio would go on with no button to stop it.
  useEffect(() => {
    sectionRef.current?.querySelectorAll<HTMLAudioElement>(':scope > [hidden] audio').forEach((audio) => {
      audio.pause()
    })
  }, [shown])

  useEffect(() => {
    let active = true
    getBook(id)
      .then((loaded) => {
        if (!active) return
        setBook(loaded)
        setFailed(false)
      })
      .catch(() => {
        if (active) setFailed(true)
      })
    return () => {
      active = false
    }
  }, [id, revision])

  if (failed) {
    return <p className={styles.error} role="alert">絵本を読み込めませんでした。サーバーの状態を確かめてください</p>
  }
  if (!book || book.id !== id) {
    return <p className={styles.loading}>読み込んでいます</p>
  }

  // The job is followed only while pages are being made: the history keeps the
  // state after a reload, when the job may be long gone.
  const bookJobId = started && book.pages.some((page) => isMaking(page.status)) ? started.jobId : undefined

  return (
    <section ref={sectionRef} className={styles.book}>
      <h2 className={styles.title}>{book.title || book.request_text}</h2>
      {bookJobId && (
        <div className={styles.progress}>
          <ProgressPanel bookId={book.id} jobId={bookJobId} onDone={reload} onFailed={reload} />
        </div>
      )}
      {book.pages.map((page, i) => (
        // Every page stays mounted, so a page keeps following its own job while another one is shown.
        <div key={page.index} hidden={i + 1 !== shown}>
          <PageView bookId={book.id} page={page} revision={revision} onChanged={reload} />
        </div>
      ))}
      <PageNavigator current={shown} total={total} onMove={setCurrent} />
    </section>
  )
}

export default BookPage
