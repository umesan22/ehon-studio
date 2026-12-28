import { useCallback, useEffect, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { ApiError, generateBook, getBook, planDraft, saveDraftPlan } from '@/api/books'
import ProgressPanel from '@/components/ProgressPanel/ProgressPanel'
import type { BookPageState } from '@/pages/BookPage/BookPage'
import type { Book } from '@/types'
import styles from '@/pages/SynopsisPage/SynopsisPage.module.scss'

// The same limits as the server, counted in code points as the server does.
const MAX_TITLE = 40
const MAX_NAME = 20
const MAX_LINE = 100

const BUSY_MESSAGE = 'あらすじを作っている途中です。終わってから、もう一度ためしてください'
const SAVE_FAILED_MESSAGE = '保存できませんでした。サーバーの状態を確かめてください'
const PLAN_FAILED_MESSAGE = 'あらすじを作れませんでした。サーバーの状態を確かめてください'
const GENERATE_FAILED_MESSAGE = '絵本を作れませんでした。サーバーの状態を確かめてください'
const TOO_LONG_MESSAGE = `題名は${MAX_TITLE}文字、名前は${MAX_NAME}文字、あらすじは1ページ${MAX_LINE}文字までにしてください`
const COLON_MESSAGE = '主人公の名前に「:」は使えません'
const REPLAN_CONFIRM = '題名、主人公、あらすじを作り直します。いま入っている内容は消えます。よろしいですか？'

type Fields = {
  title: string
  name: string
  lines: string[]
}

type PlanJob = {
  id: string
  running: boolean
}

function length(text: string): number {
  return [...text.trim()].length
}

// The character sheet is "name: look". A sheet without ": " has no name.
function characterName(sheet: string): string {
  const at = sheet.indexOf(': ')
  return at < 0 ? '' : sheet.slice(0, at).trim()
}

// The synopsis is saved as "N. ..." lines. One line for each page, empty when it is missing.
function synopsisLines(synopsis: string, count: number): string[] {
  const lines = synopsis ? synopsis.split('\n').map((line) => line.replace(/^\d+\.\s?/, '')) : []
  return Array.from({ length: count }, (_, i) => lines[i] ?? '')
}

function oneLine(text: string): string {
  return text.replace(/\r\n|\r|\n/g, ' ')
}

function fieldsOf(book: Book): Fields {
  return {
    title: book.title,
    name: characterName(book.character_sheet),
    lines: synopsisLines(book.synopsis, book.page_count),
  }
}

function isBookPageState(value: unknown): value is BookPageState {
  if (typeof value !== 'object' || value === null) return false
  return typeof (value as Record<string, unknown>).jobId === 'string'
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.status === 409 ? BUSY_MESSAGE : fallback
}

function SynopsisPage() {
  const { id = '' } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [book, setBook] = useState<Book | null>(null)
  const [fields, setFields] = useState<Fields | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  // The job of あらすじを作る, from the new book screen or from this one.
  const [planJob, setPlanJob] = useState<PlanJob | null>(() =>
    isBookPageState(location.state) ? { id: location.state.jobId, running: true } : null,
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  // The job is followed once: after a reload the history would give a job that may be long gone.
  useEffect(() => {
    if (isBookPageState(location.state)) {
      void navigate(location.pathname, { replace: true, state: null })
    }
  }, [location, navigate])

  useEffect(() => {
    let active = true
    getBook(id)
      .then((loaded) => {
        if (!active) return
        setBook(loaded)
        setFields(fieldsOf(loaded))
        setLoadFailed(false)
        // The server tells the job making the synopsis, also after a reload or from the list.
        const planJobId = loaded.plan_job_id
        if (planJobId) setPlanJob((job) => (job?.id === planJobId ? job : { id: planJobId, running: true }))
      })
      .catch(() => {
        if (active) setLoadFailed(true)
      })
    return () => {
      active = false
    }
  }, [id, revision])

  // The message of a 409 told to wait for this job: it is over once the job ends.
  const handlePlanDone = useCallback(() => {
    setPlanJob(null)
    setError(null)
    setRevision((r) => r + 1)
  }, [])
  const handlePlanEnded = useCallback(() => {
    setPlanJob((job) => (job ? { ...job, running: false } : job))
    setError(null)
  }, [])

  if (loadFailed) {
    return (
      <p className={styles.error} role="alert">
        絵本を読み込めませんでした。サーバーの状態を確かめてください
      </p>
    )
  }
  if (!book || !fields || book.id !== id) {
    return <p className={styles.loading}>読み込んでいます</p>
  }
  // Its pages are made already: the book screen shows them.
  if (!book.draft || book.pages.length > 0) {
    return <Navigate to={`/books/${encodeURIComponent(book.id)}`} replace />
  }

  const planning = planJob?.running ?? false
  const locked = planning || busy
  const hasContent = [fields.title, fields.name, ...fields.lines].some((text) => text.trim() !== '')
  const tooLong =
    length(fields.title) > MAX_TITLE ||
    length(fields.name) > MAX_NAME ||
    fields.lines.some((line) => length(line) > MAX_LINE)
  // The character sheet is "name: look": the server refuses a name with ":".
  const badName = fields.name.includes(':')
  const complete = fields.lines.every((line) => line.trim() !== '')

  function update(change: Partial<Fields>): void {
    setFields((prev) => (prev ? { ...prev, ...change } : prev))
    setSaved(false)
  }

  // One line for each page: a typed or pasted line break becomes a space.
  function updateLine(index: number, target: HTMLTextAreaElement): void {
    const typed = target.value
    const value = oneLine(typed)
    if (value !== typed) {
      // Changed in the field first, with the caret where it was: React then has
      // nothing to write back, which would move the caret to the end.
      const caret = oneLine(typed.slice(0, target.selectionStart)).length
      target.value = value
      target.setSelectionRange(caret, caret)
    }
    setFields((prev) => (prev ? { ...prev, lines: prev.lines.map((line, i) => (i === index ? value : line)) } : prev))
    setSaved(false)
  }

  function fail(caught: unknown, fallback: string): void {
    setError(errorMessage(caught, fallback))
    // A 409 comes from a job left or a book that is no longer a draft: the book read
    // again shows the job, or moves to the book screen.
    if (caught instanceof ApiError && caught.status === 409) setRevision((r) => r + 1)
  }

  async function save(bookId: string, current: Fields): Promise<void> {
    await saveDraftPlan(bookId, { title: current.title, character_name: current.name, synopsis: current.lines })
  }

  async function handleSave(bookId: string, current: Fields): Promise<void> {
    setBusy(true)
    setError(null)
    try {
      await save(bookId, current)
      setSaved(true)
    } catch (caught) {
      fail(caught, SAVE_FAILED_MESSAGE)
    } finally {
      setBusy(false)
    }
  }

  async function handlePlan(bookId: string): Promise<void> {
    if (hasContent && !window.confirm(REPLAN_CONFIRM)) return
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      const { job_id } = await planDraft(bookId)
      setPlanJob({ id: job_id, running: true })
    } catch (caught) {
      fail(caught, PLAN_FAILED_MESSAGE)
    } finally {
      setBusy(false)
    }
  }

  async function handleGenerate(bookId: string, current: Fields): Promise<void> {
    setBusy(true)
    setError(null)
    let started: BookPageState
    try {
      await save(bookId, current)
      const { job_id } = await generateBook(bookId)
      started = { jobId: job_id }
    } catch (caught) {
      fail(caught, GENERATE_FAILED_MESSAGE)
      setBusy(false)
      return
    }
    await navigate(`/books/${encodeURIComponent(bookId)}`, { state: started })
  }

  return (
    <section className={styles.synopsis}>
      <h2>あらすじの確認</h2>
      <p className={styles.meta}>
        {book.request_text ? `「${book.request_text}」の絵本` : 'あらすじを自分で書く絵本'}（{book.page_count}ページ）
      </p>
      {planJob && (
        <ProgressPanel
          bookId={book.id}
          jobId={planJob.id}
          onDone={handlePlanDone}
          onFailed={handlePlanEnded}
          onCanceled={handlePlanEnded}
        />
      )}
      <form
        className={styles.form}
        onSubmit={(event) => {
          event.preventDefault()
          if (!locked && !tooLong && !badName) void handleSave(book.id, fields)
        }}
      >
        <fieldset disabled={locked}>
          <div className={styles.field}>
            <label htmlFor="synopsis-title">題名</label>
            <input
              id="synopsis-title"
              value={fields.title}
              maxLength={MAX_TITLE}
              onChange={(e) => update({ title: e.target.value })}
            />
          </div>
          <div className={styles.field}>
            <label htmlFor="synopsis-name">主人公の名前</label>
            <input
              id="synopsis-name"
              value={fields.name}
              maxLength={MAX_NAME}
              onChange={(e) => update({ name: e.target.value })}
            />
          </div>
          <p className={styles.note}>題名や主人公の名前が空のときは、絵本を作るときにあらすじから決めます。</p>
          <ol className={styles.lines} aria-label="あらすじ">
            {fields.lines.map((line, i) => (
              <li key={i} className={styles.field}>
                <label htmlFor={`synopsis-line-${i + 1}`}>{i + 1}ページ目</label>
                <textarea
                  id={`synopsis-line-${i + 1}`}
                  rows={2}
                  value={line}
                  maxLength={MAX_LINE}
                  onChange={(e) => updateLine(i, e.target)}
                />
              </li>
            ))}
          </ol>
        </fieldset>
        {tooLong && (
          <p className={styles.error} role="alert">
            {TOO_LONG_MESSAGE}
          </p>
        )}
        {badName && (
          <p className={styles.error} role="alert">
            {COLON_MESSAGE}
          </p>
        )}
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
        {saved && <p className={styles.note}>保存しました</p>}
        {!complete && <p className={styles.note}>すべてのページのあらすじを書くと、絵本を作れます。</p>}
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.primary}
            disabled={locked || tooLong || badName || !complete}
            onClick={() => void handleGenerate(book.id, fields)}
          >
            この内容で絵本を作る
          </button>
          <button type="submit" disabled={locked || tooLong || badName}>
            保存
          </button>
          {/* Without a theme the model has nothing to make the synopsis from. */}
          {book.request_text && (
            <button type="button" disabled={locked} onClick={() => void handlePlan(book.id)}>
              {hasContent ? 'あらすじを作り直す' : 'あらすじを作る'}
            </button>
          )}
        </div>
      </form>
    </section>
  )
}

export default SynopsisPage
