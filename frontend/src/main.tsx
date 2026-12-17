import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, HashRouter } from 'react-router'
import { STATIC_SAMPLES } from '@/api/samples'
import App from '@/App'
import '@/styles/global.scss'

// A static host has only index.html: the address after # keeps a reload on the same book.
const Router = STATIC_SAMPLES ? HashRouter : BrowserRouter

const root = document.getElementById('root')
if (!root) {
  throw new Error('#root element is missing')
}

createRoot(root).render(
  <StrictMode>
    <Router>
      <App />
    </Router>
  </StrictMode>,
)
