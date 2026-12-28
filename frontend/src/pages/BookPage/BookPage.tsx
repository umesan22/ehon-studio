import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { ApiError, bookPdfUrl, deleteBook, editBookTitle, getBook, resumeBook } from '@/api/books'
import DeleteBookDialog from '@/components/DeleteBookDialog/DeleteBookDialog'
import PageNavigator from '@/components/PageNavigator/PageNavigator'
import PageView from '@/components/PageView/PageView'
import ProgressPanel from '@/components/ProgressPanel/ProgressPanel'
import TitleEditor from '@/components/TitleEditor/TitleEditor'
import { synopsisLines } from '@/synopsis'
import type { Book, PageStatus } from '@/types'
import styles from '@/pages/BookPage/BookPage.module.scss'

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

type Props = {
  // The sample books on GitHub Pages: only reading and listening.
  readOnly?: boolean
}

function BookPage({ readOnly = false }: Props) {
  const { id = '' } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const started = isBookPageState(location.state) ? location.state : null
  const [current, setCurrent] = useState(1)
  const [book, setBook] = useState<Book | null>(null)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  // The job of 続きから作る, followed until it ends even while it waits behind another job.
  const [resumeJobId, setResumeJobId] = useState<string | null>(null)
  const [resuming, setResuming] = useState(false)
  const [resumeFailed, setResumeFailed] = useState(false)
  const sectionRef = useRef<HTMLElement>(null)
  const pdfNoteId = useId()
  // The pages being saved or made again. Their files change, so no PDF is made meanwhile.
  const [busyPages, setBusyPages] = useState<ReadonlySet<number>>(() => new Set())

  const reload = useCallback(() => setRevision((r) => r + 1), [])
  const handleResumeEnded = useCallback(() => {
    setResumeJobId(null)
    setRevision((r) => r + 1)
  }, [])
  const handleBusyChange = useCallback((index: number, busy: boolean) => {
    setBusyPages((prev) => {
      if (prev.has(index) === busy) return prev
      const next = new Set(prev)
      if (busy) next.add(index)
      else next.delete(index)
      return next
    })
  }, [])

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
    return (
      <p className={styles.error} role="alert">
        {readOnly ? '絵本を読み込めませんでした' : '絵本を読み込めませんでした。サーバーの状態を確かめてください'}
      </p>
    )
  }
  if (!book || book.id !== id) {
    return <p className={styles.loading}>読み込んでいます</p>
  }

  // A draft has no pages yet: its synopsis is checked first.
  if (!readOnly && book.draft && book.pages.length === 0) {
    return <Navigate to={`/books/${encodeURIComponent(book.id)}/synopsis`} replace />
  }

  // The job is followed only while pages are being made: the history keeps the
  // state after a reload, when the job may be long gone.
  const bookJobId =
    resumeJobId ?? (started && book.pages.some((page) => isMaking(page.status)) ? started.jobId : undefined)

  // The server makes a PDF only of a book whose pages are all done and not being made again.
  const finished = book.pages.length > 0 && book.pages.every((page) => page.status === 'done')
  const canDownload = finished && busyPages.size === 0
  // The server refuses to delete a book, or change its title, while a job is making its pages.
  const canChange = !book.pages.some((page) => isMaking(page.status)) && busyPages.size === 0 && resumeJobId === null
  const canResume = canChange && book.pages.some((page) => page.status === 'canceled')
  const title = book.title || book.request_text

  async function handleResume(bookId: string): Promise<void> {
    setResuming(true)
    setResumeFailed(false)
    try {
      const { job_id } = await resumeBook(bookId)
      setResumeJobId(job_id)
    } catch {
      setResumeFailed(true)
    } finally {
      setResuming(false)
    }
  }

  async function handleDelete(bookId: string): Promise<void> {
    try {
      await deleteBook(bookId)
    } catch (error) {
      // Already gone: the same as deleting it now.
      if (!(error instanceof ApiError && error.status === 404)) throw error
    }
    await navigate('/books')
  }

  async function handleSaveTitle(bookId: string, newTitle: string): Promise<void> {
    const saved = await editBookTitle(bookId, newTitle)
    // Only the title: the pages on the screen follow their own jobs.
    setBook((prev) => (prev && prev.id === saved.id ? { ...prev, title: saved.title } : prev))
  }

  return (
    <section ref={sectionRef} className={styles.book}>
      {/* The samples have no server: the title cannot be changed. */}
      {readOnly ? (
        <h2 className={styles.title}>{title}</h2>
      ) : (
        <TitleEditor title={title} disabled={!canChange} onSave={(newTitle) => handleSaveTitle(book.id, newTitle)} />
      )}
      {bookJobId && (
        <div className={styles.progress}>
          {resumeJobId ? (
            <ProgressPanel
              bookId={book.id}
              jobId={resumeJobId}
              onDone={handleResumeEnded}
              onFailed={handleResumeEnded}
              onCanceled={handleResumeEnded}
            />
          ) : (
            <ProgressPanel bookId={book.id} jobId={bookJobId} onDone={reload} onFailed={reload} onCanceled={reload} />
          )}
        </div>
      )}
      {!readOnly && canResume && (
        <div className={styles.resume}>
          <p>作るのをやめたページがあります。やめたところから続きを作れます</p>
          {resumeFailed && (
            <p className={styles.error} role="alert">
              続きを作れませんでした。サーバーの状態を確かめてください
            </p>
          )}
          <button type="button" disabled={resuming} onClick={() => handleResume(book.id)}>
            続きから作る
          </button>
        </div>
      )}
      {book.pages.map((page, i) => (
        // Every page stays mounted, so a page keeps following its own job while another one is shown.
        <div key={page.index} hidden={i + 1 !== shown}>
          <PageView
            bookId={book.id}
            // The book is read again only when 続きから作る ends: its stopped pages are being made meanwhile.
            page={resumeJobId !== null && page.status === 'canceled' ? { ...page, status: 'running' } : page}
            ageRange={book.age_range}
            revision={revision}
            synopsisLine={book.synopsis ? synopsisLines(book.synopsis, book.page_count)[page.index - 1] : undefined}
            onChanged={reload}
            onBusyChange={handleBusyChange}
            readOnly={readOnly}
          />
        </div>
      ))}
      <div className={styles.footer}>
        <PageNavigator current={shown} total={total} onMove={setCurrent} />
        {/* The samples have no server: no PDF and no deleting. */}
        {!readOnly && (
          <>
            <div className={styles.download}>
              {canDownload ? (
                <a className={styles.downloadButton} href={bookPdfUrl(book.id)} download>
                  PDF で絵本をダウンロード
                </a>
              ) : (
                <>
                  <button type="button" disabled aria-describedby={finished ? undefined : pdfNoteId}>
                    PDF で絵本をダウンロード
                  </button>
                  {!finished && (
                    <p id={pdfNoteId} className={styles.note}>
                      すべてのページができると PDF にできます
                    </p>
                  )}
                </>
              )}
            </div>
            <div className={styles.delete}>
              <button type="button" disabled={!canChange} onClick={() => setConfirmingDelete(true)}>
                この絵本を削除
              </button>
            </div>
          </>
        )}
      </div>
      {confirmingDelete && (
        <DeleteBookDialog
          title={title}
          onDelete={() => handleDelete(book.id)}
          onClose={() => setConfirmingDelete(false)}
        />
      )}
    </section>
  )
}

export default BookPage
