import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router'
import { getHealth } from '@/api/client'
import { STATIC_SAMPLES } from '@/api/samples'
import BookPage from '@/pages/BookPage/BookPage'
import BooksPage from '@/pages/BooksPage/BooksPage'
import DictionaryPage from '@/pages/DictionaryPage/DictionaryPage'
import NewBookPage from '@/pages/NewBookPage/NewBookPage'
import SamplesPage from '@/pages/SamplesPage/SamplesPage'
import SetupPage from '@/pages/SetupPage/SetupPage'
import SynopsisPage from '@/pages/SynopsisPage/SynopsisPage'
import styles from '@/App.module.scss'

type ServerStatus = 'connected' | 'unreachable'

const STATUS_TEXT: Record<ServerStatus, string> = {
  connected: 'サーバーに接続しました',
  unreachable: 'サーバーに接続できません',
}

function Studio() {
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
        <nav className={styles.nav} aria-label="メニュー">
          <NavLink to="/" end>
            新しい絵本
          </NavLink>
          <NavLink to="/books" end>
            作った絵本
          </NavLink>
          <NavLink to="/dictionary">読み方辞書</NavLink>
        </nav>
        {status && (
          <p className={styles.serverStatus} data-status={status}>
            {STATUS_TEXT[status]}
          </p>
        )}
      </header>
      <Routes>
        <Route path="/" element={<NewBookPage />} />
        <Route path="/books" element={<BooksPage />} />
        <Route path="/books/:id" element={<BookPage />} />
        <Route path="/books/:id/synopsis" element={<SynopsisPage />} />
        <Route path="/dictionary" element={<DictionaryPage />} />
      </Routes>
    </main>
  )
}

// GitHub Pages: the sample books only, with no server. Nothing is made or changed.
function Samples() {
  return (
    <main className={styles.app}>
      <header className={styles.header}>
        <h1>えほんスタジオ</h1>
        <nav className={styles.nav} aria-label="メニュー">
          <NavLink to="/" end>
            サンプルの絵本
          </NavLink>
        </nav>
      </header>
      <p className={styles.sampleNotice}>これは生成済みのサンプルです</p>
      <Routes>
        <Route path="/" element={<SamplesPage />} />
        <Route path="/books/:id" element={<BookPage readOnly />} />
      </Routes>
    </main>
  )
}

function App() {
  if (STATIC_SAMPLES) {
    return <Samples />
  }
  // The desktop app's first run: the setup page until the Python environment and the models are ready.
  const setup = window.ehon?.setup
  if (setup) {
    return <SetupPage setup={setup} />
  }
  return <Studio />
}

export default App
