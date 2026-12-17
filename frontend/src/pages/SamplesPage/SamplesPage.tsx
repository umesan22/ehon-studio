import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { listSamples, sampleFileUrl } from '@/api/samples'
import type { Book } from '@/types'
import styles from '@/pages/SamplesPage/SamplesPage.module.scss'

// The cover: the first page with its text, or without it.
function cover(book: Book): string | null {
  const first = book.pages[0]
  return first?.image_with_text ?? first?.image ?? null
}

function SamplesPage() {
  const [books, setBooks] = useState<Book[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    listSamples()
      .then((loaded) => {
        if (active) setBooks(loaded)
      })
      .catch(() => {
        if (active) setFailed(true)
      })
    return () => {
      active = false
    }
  }, [])

  if (failed) {
    return (
      <p className={styles.error} role="alert">
        サンプルを読み込めませんでした
      </p>
    )
  }
  if (!books) {
    return <p className={styles.loading}>読み込んでいます</p>
  }
  if (books.length === 0) {
    return <p className={styles.loading}>サンプルの絵本はまだありません</p>
  }

  return (
    <section className={styles.samples}>
      <h2 className={styles.heading}>サンプルの絵本</h2>
      <ul className={styles.list}>
        {books.map((book) => {
          const title = book.title || book.request_text
          const image = cover(book)
          return (
            <li key={book.id}>
              <Link to={`/books/${encodeURIComponent(book.id)}`} className={styles.card}>
                {image ? (
                  <img src={sampleFileUrl(book.id, image)} alt="" />
                ) : (
                  <span className={styles.noCover} aria-hidden="true" />
                )}
                <span className={styles.title}>{title}</span>
                <span className={styles.pages}>{book.pages.length}ページ</span>
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export default SamplesPage
