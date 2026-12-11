import { useEffect, useState } from 'react'
import { Route, Routes, useParams } from 'react-router'
import { getHealth } from './api/client'
import styles from './App.module.scss'
import NewBookPage from './pages/NewBookPage/NewBookPage'

// Placeholder until the book screen is built (Task17 and later).
function BookPlaceholder() {
  const { id } = useParams()
  return <p>絵本 {id} を作っています</p>
}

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
    <main className={styles.app}>
      <header className={styles.header}>
        <h1>えほんスタジオ</h1>
        {status && (
          <p className={styles.serverStatus} data-status={status}>
            {STATUS_TEXT[status]}
          </p>
        )}
      </header>
      <Routes>
        <Route path="/" element={<NewBookPage />} />
        <Route path="/books/:id" element={<BookPlaceholder />} />
      </Routes>
    </main>
  )
}

export default App
