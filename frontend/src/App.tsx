import { useEffect, useState } from 'react'
import { getHealth } from './api/client'

type ServerStatus = 'connected' | 'unreachable'

const STATUS_TEXT: Record<ServerStatus, string> = {
  connected: 'サーバーに接続しました',
  unreachable: 'サーバーに接続できません',
}

function App() {
  const [status, setStatus] = useState<ServerStatus | null>(null)

  useEffect(() => {
    let active = true
    getHealth()
      .then(() => {
        if (active) setStatus('connected')
      })
      .catch(() => {
        if (active) setStatus('unreachable')
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <main>
      <h1>えほんスタジオ</h1>
      {status && <p>{STATUS_TEXT[status]}</p>}
    </main>
  )
}

export default App
