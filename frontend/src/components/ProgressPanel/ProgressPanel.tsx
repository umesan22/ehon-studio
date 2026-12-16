import { useEffect, useRef, useState } from 'react'
import { regeneratePage } from '../../api/books'
import { useJobEvents } from '../../hooks/useJobEvents'
import type { RegenerateTarget } from '../../types'

const FAILED_STAGE_NAMES: Record<string, string> = {
  plan: '主人公作り',
  story: 'おはなし作り',
  reading: '読み方の確認',
  image: '絵を描くところ',
  textlayer: '文字入れ',
  tts: '読み上げの録音',
}

const WAITING_LABEL = '準備しています'
const RETRY_FAILED_MESSAGE = 'やり直せませんでした。サーバーの状態を確かめてください'

function failedText(message: string, label: string): string {
  const stage = message.split(':', 1)[0]
  // Own keys only: a message such as "constructor: ..." must not pick up Object.prototype.
  if (!Object.hasOwn(FAILED_STAGE_NAMES, stage)) {
    return label
  }
  return `${FAILED_STAGE_NAMES[stage]}で止まりました`
}

type Props = {
  bookId: string
  // The page the job makes. Without it, as for the job that makes every page of a book,
  // a failed job has no もう一度.
  pageIndex?: number
  jobId: string
  onDone: () => void
  onFailed?: () => void
  // What もう一度 makes again: the part the failed job was making.
  retryTarget?: RegenerateTarget
}

function ProgressPanel({ bookId, pageIndex, jobId, onDone, onFailed, retryTarget = 'all' }: Props) {
  const [retryJob, setRetryJob] = useState<{ from: string; to: string } | null>(null)
  const currentJobId = retryJob?.from === jobId ? retryJob.to : jobId
  const event = useJobEvents(currentJobId, onDone)
  const [retrying, setRetrying] = useState(false)
  const [retryError, setRetryError] = useState(false)
  const onFailedRef = useRef(onFailed)
  const failed = event?.stage === 'failed'

  useEffect(() => {
    onFailedRef.current = onFailed
  }, [onFailed])

  useEffect(() => {
    if (failed) onFailedRef.current?.()
  }, [failed, currentJobId])

  async function handleRetry(): Promise<void> {
    if (pageIndex === undefined) return
    setRetrying(true)
    setRetryError(false)
    try {
      const { job_id } = await regeneratePage(bookId, pageIndex, retryTarget)
      setRetryJob({ from: jobId, to: job_id })
    } catch {
      setRetryError(true)
    } finally {
      setRetrying(false)
    }
  }

  if (event?.stage === 'failed') {
    return (
      <section>
        <p>{failedText(event.message, event.label)}</p>
        {retryError && <p role="alert">{RETRY_FAILED_MESSAGE}</p>}
        {pageIndex !== undefined && (
          <button type="button" onClick={handleRetry} disabled={retrying}>
            もう一度
          </button>
        )}
      </section>
    )
  }

  const label = event?.label ?? WAITING_LABEL
  const percent = event?.overall_percent ?? 0
  // Loading a model has no progress: the percent stays and the bar moves without a value.
  const loading = event?.stage === 'loading'

  return (
    <section>
      <p>
        {label} {percent}%
      </p>
      {loading ? (
        <progress aria-label={label} max={100} />
      ) : (
        <progress aria-label={label} max={100} value={percent} />
      )}
    </section>
  )
}

export default ProgressPanel
