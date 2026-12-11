import { useCallback, useEffect, useState } from 'react'
import { useLocation, useParams } from 'react-router'
import { getBook } from '../../api/books'
import PageView from '../../components/PageView/PageView'
import type { Book } from '../../types'
import styles from './BookPage.module.scss'

export type BookPageState = {
  jobId: string
  pageIndex: number
}

function isBookPageState(value: unknown): value is BookPageState {
  if (typeof value !== 'object' || value === null) return false
  const state = value as Record<string, unknown>
  return typeof state.jobId === 'string' && typeof state.pageIndex === 'number'
}

function BookPage() {
  const { id = '' } = useParams()
  const location = useLocation()
  const started = isBookPageState(location.state) ? location.state : null
  const [book, setBook] = useState<Book | null>(null)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)

  const reload = useCallback(() => setRevision((r) => r + 1), [])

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

  return (
    <section className={styles.book}>
      <h2 className={styles.title}>{book.request_text}</h2>
      {book.pages.map((page) => {
        // The job is followed only while the page is being made: the history keeps
        // the state after a reload, when the job may be long gone.
        const making = page.status === 'pending' || page.status === 'running'
        const initialJobId = making && started?.pageIndex === page.index ? started.jobId : undefined
        return (
          <PageView
            key={page.index}
            bookId={book.id}
            page={page}
            revision={revision}
            initialJobId={initialJobId}
            onChanged={reload}
          />
        )
      })}
    </section>
  )
}

export default BookPage
