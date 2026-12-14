import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { getBook } from '../../api/books'
import PageNavigator, { type StartedPage } from '../../components/PageNavigator/PageNavigator'
import PageView from '../../components/PageView/PageView'
import type { Book, PageStatus } from '../../types'
import styles from './BookPage.module.scss'

export type BookPageState = StartedPage

function isBookPageState(value: unknown): value is BookPageState {
  if (typeof value !== 'object' || value === null) return false
  const state = value as Record<string, unknown>
  return typeof state.jobId === 'string' && typeof state.pageIndex === 'number'
}

function isMaking(status: PageStatus): boolean {
  return status === 'pending' || status === 'running'
}

function BookPage() {
  const { id = '' } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  // The page whose job is followed: the first page from the new book screen, then each added page.
  // It is kept in the history, so the job is followed again after a reload.
  const started = isBookPageState(location.state) ? location.state : null
  const [current, setCurrent] = useState(started?.pageIndex ?? 1)
  const [book, setBook] = useState<Book | null>(null)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const sectionRef = useRef<HTMLElement>(null)

  const reload = useCallback(() => setRevision((r) => r + 1), [])

  function handleAdded(page: StartedPage): void {
    navigate(location, { replace: true, state: page })
    setCurrent(page.pageIndex)
    reload()
  }

  const total = book?.pages.length ?? 0
  // Until the book is loaded again, an added page is not in it yet.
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

  const last = book.pages.at(-1)
  const lastMaking = last !== undefined && isMaking(last.status)

  return (
    <section ref={sectionRef} className={styles.book}>
      <h2 className={styles.title}>{book.title || book.request_text}</h2>
      {book.pages.map((page, i) => {
        // The job is followed only while the page is being made: the history keeps
        // the state after a reload, when the job may be long gone.
        const initialJobId =
          isMaking(page.status) && started?.pageIndex === page.index ? started.jobId : undefined
        // Every page stays mounted, so a page keeps following its job while another one is shown.
        return (
          <div key={page.index} hidden={i + 1 !== shown}>
            <PageView
              bookId={book.id}
              page={page}
              revision={revision}
              initialJobId={initialJobId}
              onChanged={reload}
            />
          </div>
        )
      })}
      <PageNavigator
        bookId={book.id}
        current={shown}
        total={total}
        making={lastMaking}
        onMove={setCurrent}
        onAdded={handleAdded}
      />
    </section>
  )
}

export default BookPage
