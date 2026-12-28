import { useEffect, useId, useState } from 'react'
import { AGE_LABELS, MAX_CHARS, countChars } from '@/ageRules'
import { bookFileUrl, cancelJob, editPageText, regeneratePage, saveSynopsisLine } from '@/api/books'
import AudioPlayer from '@/components/AudioPlayer/AudioPlayer'
import FixReadingDialog from '@/components/FixReadingDialog/FixReadingDialog'
import ProgressPanel from '@/components/ProgressPanel/ProgressPanel'
import RegenerateMenu from '@/components/RegenerateMenu/RegenerateMenu'
import SynopsisLine from '@/components/SynopsisLine/SynopsisLine'
import type { AgeRange, Page, RegenerateTarget } from '@/types'
import styles from '@/components/PageView/PageView.module.scss'

const REGENERATE_FAILED_MESSAGE = '作り直せませんでした。サーバーの状態を確かめてください'
const SAVE_FAILED_MESSAGE = '保存できませんでした。サーバーの状態を確かめてください'
const REWRITE_CONFIRM =
  'あらすじに沿って、このページを本文から作り直します。いまの本文は書き換わります。よろしいですか？'

type Props = {
  bookId: string
  page: Page
  ageRange: AgeRange
  revision: number
  // The synopsis line of the page. Not shown when the book has no synopsis.
  synopsisLine?: string
  initialJobId?: string
  onChanged: () => void
  // Told whether the page is being saved or made again, and told false when the page goes away.
  onBusyChange?: (index: number, busy: boolean) => void
  // The sample books: no editing, no making again and no dictionary.
  readOnly?: boolean
}

type Job = {
  id: string
  target: RegenerateTarget
}

function PageView({
  bookId,
  page,
  ageRange,
  revision,
  synopsisLine,
  initialJobId,
  onChanged,
  onBusyChange,
  readOnly = false,
}: Props) {
  // The job that makes the page from the start counts as "all".
  const [jobs, setJobs] = useState<Job[]>(initialJobId ? [{ id: initialJobId, target: 'all' }] : [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showPlain, setShowPlain] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)
  // The synopsis line is being edited: the page is not made again with the line saved before.
  const [editingSynopsis, setEditingSynopsis] = useState(false)
  // The word of the warnings whose reading is being fixed.
  const [fixing, setFixing] = useState<string | null>(null)

  const following = jobs.length > 0
  const hasAudio = page.audio !== null
  const working = busy || following

  const lengthNoteId = useId()
  const maxChars = MAX_CHARS[ageRange]
  const draftChars = draft === null ? 0 : countChars(draft)
  const tooLong = draftChars > maxChars

  useEffect(() => {
    if (!onBusyChange) return
    onBusyChange(page.index, working)
    return () => onBusyChange(page.index, false)
  }, [onBusyChange, page.index, working])

  function handleJobDone(): void {
    const rest = jobs.slice(1)
    setJobs(rest)
    if (rest.length === 0) onChanged()
  }

  // やめる stops the making of the page: the jobs still waiting after it are stopped too.
  function handleJobCanceled(): void {
    for (const job of jobs.slice(1)) {
      // A job that ended already cannot be stopped; the page is read again either way.
      cancelJob(job.id).catch(() => undefined)
    }
    setJobs([])
    onChanged()
  }

  async function handleRegenerate(target: RegenerateTarget): Promise<void> {
    // A page without text, as one whose story failed, has no text to lose.
    if (target === 'all' && page.text.trim() !== '' && !window.confirm(REWRITE_CONFIRM)) return
    setBusy(true)
    setError(null)
    try {
      const { job_id } = await regeneratePage(bookId, page.index, target)
      setJobs([{ id: job_id, target }])
    } catch {
      setError(REGENERATE_FAILED_MESSAGE)
    } finally {
      setBusy(false)
    }
  }

  async function handleSave(text: string): Promise<void> {
    setBusy(true)
    setError(null)
    try {
      await editPageText(bookId, page.index, text)
    } catch {
      setError(SAVE_FAILED_MESSAGE)
      setBusy(false)
      return
    }
    setDraft(null)
    // Shows the saved text and its warnings while the jobs run.
    onChanged()
    // Not "all": the picture stays. The server runs the jobs one at a time in this order.
    const targets: RegenerateTarget[] = hasAudio ? ['text', 'audio'] : ['text']
    const started: Job[] = []
    try {
      for (const target of targets) {
        const { job_id } = await regeneratePage(bookId, page.index, target)
        started.push({ id: job_id, target })
      }
    } catch {
      setError(REGENERATE_FAILED_MESSAGE)
    } finally {
      setBusy(false)
    }
    if (started.length > 0) setJobs(started)
  }

  // Only saved: the page is made again when one of the menu is chosen.
  async function handleSaveSynopsisLine(line: string): Promise<void> {
    await saveSynopsisLine(bookId, page.index, line)
    onChanged()
  }

  function handleReadingSaved(): void {
    setFixing(null)
    // The same text: PATCH makes its reading again with the new dictionary entry.
    void handleSave(page.text)
  }

  const imageName = showPlain ? page.image : (page.image_with_text ?? page.image)

  return (
    <article className={styles.page} aria-label={`${page.index}ページ`}>
      <div className={styles.picture}>
        <span className={styles.number} aria-hidden="true">
          {page.index}
        </span>
        {imageName ? (
          <img src={bookFileUrl(bookId, imageName, revision)} alt={page.text} />
        ) : (
          <p className={styles.pictureEmpty}>まだ絵がありません</p>
        )}
        {page.image && (
          <label className={styles.switch}>
            <input
              type="checkbox"
              role="switch"
              checked={showPlain}
              onChange={(event) => setShowPlain(event.target.checked)}
            />
            文字なしの絵を見る
          </label>
        )}
      </div>

      <div className={styles.body}>
        {draft === null ? (
          <div className={styles.textRow}>
            <p className={styles.text}>{page.text}</p>
            {!following && !readOnly && (
              <button
                type="button"
                className={styles.editButton}
                aria-label="本文を編集"
                title="本文を編集"
                disabled={busy}
                onClick={() => setDraft(page.text)}
              >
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
              </button>
            )}
          </div>
        ) : (
          <form
            className={styles.edit}
            onSubmit={(event) => {
              event.preventDefault()
              void handleSave(draft)
            }}
          >
            <textarea
              aria-label="本文"
              aria-describedby={tooLong ? lengthNoteId : undefined}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
            />
            {/* Not role="alert": it would be read out at every character typed. */}
            {tooLong && (
              <p id={lengthNoteId} className={styles.lengthNote}>
                {`${AGE_LABELS[ageRange]}の目安の${maxChars}文字を超えています（いま${draftChars}文字）。`}
                文字入れに失敗する可能性があります
              </p>
            )}
            <div className={styles.editActions}>
              <button type="submit" className={styles.save} disabled={busy}>
                保存
              </button>
              <button type="button" disabled={busy} onClick={() => setDraft(null)}>
                やめる
              </button>
            </div>
          </form>
        )}

        {synopsisLine !== undefined && (
          <SynopsisLine
            line={synopsisLine}
            disabled={working}
            readOnly={readOnly}
            onSave={handleSaveSynopsisLine}
            onEditingChange={setEditingSynopsis}
          />
        )}

        {page.warnings.length > 0 && !readOnly && (
          <section className={styles.callout}>
            <p id={`warnings-${page.index}`}>読み方を確認してください</p>
            <ul aria-labelledby={`warnings-${page.index}`}>
              {page.warnings.map((word) => (
                <li key={word}>
                  <span>{word}</span>
                  <button
                    type="button"
                    className={styles.fixReading}
                    aria-label={`「${word}」の読みを直す`}
                    disabled={busy || following || draft !== null}
                    onClick={() => setFixing(word)}
                  >
                    読みを直す
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        {fixing !== null && (
          <FixReadingDialog
            bookId={bookId}
            word={fixing}
            hasAudio={hasAudio}
            onClose={() => setFixing(null)}
            onSaved={handleReadingSaved}
          />
        )}

        {page.audio && <AudioPlayer src={bookFileUrl(bookId, page.audio, revision)} />}

        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}

        {following ? (
          <ProgressPanel
            bookId={bookId}
            pageIndex={page.index}
            jobId={jobs[0].id}
            retryTarget={jobs[0].target}
            onDone={handleJobDone}
            onCanceled={handleJobCanceled}
          />
        ) : readOnly ? null : (
          <div className={styles.tools}>
            {(page.status === 'pending' || page.status === 'running') && (
              <p className={styles.status}>このページを作っています</p>
            )}
            {page.status === 'failed' && <p className={styles.status}>このページはうまく作れませんでした</p>}
            {page.status === 'canceled' && <p className={styles.status}>このページは作るのをやめました</p>}
            <RegenerateMenu
              hasAudio={hasAudio}
              disabled={busy || draft !== null || editingSynopsis}
              onSelect={handleRegenerate}
            />
          </div>
        )}
      </div>
    </article>
  )
}

export default PageView
