import { useEffect, useRef, useState } from 'react'
import { API_BASE } from '@/api/client'
import type { ProgressEvent } from '@/types'

type Received = {
  jobId: string
  event: ProgressEvent
}

// The stream is closed after done, failed or canceled, or EventSource would reconnect and replay the job.
export function useJobEvents(jobId: string, onDone?: () => void): ProgressEvent | null {
  const [received, setReceived] = useState<Received | null>(null)
  const onDoneRef = useRef(onDone)

  useEffect(() => {
    onDoneRef.current = onDone
  }, [onDone])

  useEffect(() => {
    const source = new EventSource(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/events`)
    source.onmessage = (message: MessageEvent<string>) => {
      const event = JSON.parse(message.data) as ProgressEvent
      setReceived({ jobId, event })
      if (event.stage === 'done' || event.stage === 'failed' || event.stage === 'canceled') {
        source.close()
      }
      if (event.stage === 'done') {
        onDoneRef.current?.()
      }
    }
    return () => {
      source.close()
    }
  }, [jobId])

  return received?.jobId === jobId ? received.event : null
}
