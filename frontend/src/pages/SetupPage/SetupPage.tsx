import { useEffect, useState } from 'react'
import type { SetupBridge, SetupState, SetupStepStatus } from '@/types'
import styles from '@/pages/SetupPage/SetupPage.module.scss'

const STATUS_TEXT: Record<SetupStepStatus, string> = {
  pending: '待機中',
  running: '進めています',
  done: 'できました',
  failed: '止まりました',
}

type Props = {
  setup: SetupBridge
}

function SetupPage({ setup }: Props) {
  const [state, setState] = useState<SetupState | null>(null)
  const [retrying, setRetrying] = useState(false)

  useEffect(() => {
    let active = true
    let received = false
    const stop = setup.onState((next) => {
      received = true
      setState(next)
      setRetrying(false)
    })
    setup
      .getState()
      .then((initial) => {
        // A state sent while waiting is newer than this one.
        if (active && !received && initial !== null) setState(initial)
      })
      .catch(() => undefined)
    return () => {
      active = false
      stop()
    }
  }, [setup])

  function handleRetry(): void {
    setRetrying(true)
    setup.retry()
  }

  return (
    <main className={styles.setup}>
      <h1>えほんスタジオの準備</h1>
      <p className={styles.lead}>
        はじめて使うときだけ、絵本を作るための準備をします。モデルのダウンロードには時間がかかります。途中で閉じても、次に開いたときに続きから進めます。
      </p>

      {state === null ? (
        <p className={styles.lead}>準備の状態を読み込んでいます</p>
      ) : (
        <>
          <ol className={styles.steps} aria-label="準備の手順">
            {state.steps.map((step) => (
              <li key={step.id} className={styles.step} data-status={step.status}>
                <div className={styles.stepHead}>
                  <span className={styles.stepLabel}>{step.label}</span>
                  <span className={styles.stepStatus}>
                    {STATUS_TEXT[step.status]}
                    {step.status === 'running' && step.percent !== null && ` ${step.percent}%`}
                  </span>
                </div>
                {step.message && <p className={styles.message}>{step.message}</p>}
                {step.status === 'running' &&
                  (step.percent === null ? (
                    <progress aria-label={step.label} max={100} />
                  ) : (
                    <progress aria-label={step.label} max={100} value={step.percent} />
                  ))}
              </li>
            ))}
          </ol>

          {state.warnings.length > 0 && (
            <ul className={styles.warnings} aria-label="注意">
              {state.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}

          {state.error !== null && (
            <section className={styles.failure}>
              <p role="alert" className={styles.error}>
                {state.error}
              </p>
              {state.logFile !== null && <p className={styles.log}>くわしい記録: {state.logFile}</p>}
              <button type="button" onClick={handleRetry} disabled={retrying}>
                もう一度
              </button>
            </section>
          )}

          {state.finished && <p className={styles.lead}>準備ができました。画面を開いています</p>}
        </>
      )}
    </main>
  )
}

export default SetupPage
