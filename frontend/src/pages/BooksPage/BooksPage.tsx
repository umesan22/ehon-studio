import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { bookFileUrl, listBooks } from '../../api/books'
import type { BookSummary, BookSummaryStatus } from '../../types'
import styles from './BooksPage.module.scss'

const STATUS_TEXT: Partial<Record<BookSummaryStatus, string>> = {
  making: '作っています',
  failed: 'うまく作れなかったページがあります',
}

const DATE_FORMAT = new Intl.DateTimeFormat('ja-JP', { year: 'numeric', month: 'long', day: 'numeric' })

// null when the value is not a date, so one bad book does not break the list.
function formatDate(value: string): string | null {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : DATE_FORMAT.format(date)
}

function BookCard({ book }: { book: BookSummary }) {
  const status = STATUS_TEXT[book.status]
  const createdOn = formatDate(book.created_at)
  return (
    <Link className={styles.card} to={`/books/${encodeURIComponent(book.id)}`}>
      {book.cover ? (
        <img className={styles.cover} src={bookFileUrl(book.id, book.cover, 0)} alt="" />
      ) : (
        <div className={styles.cover} data-empty="true" />
      )}
      <span className={styles.title}>{book.title || book.request_text}</span>
      <span className={styles.meta}>
        <span>{book.page_count}ページ</span>
        {createdOn && <time dateTime={book.created_at}>{createdOn}</time>}
      </span>
      {status && (
        <span className={styles.status} data-status={book.status}>
          {status}
        </span>
      )}
    </Link>
  )
}

function BooksPage() {
  const [books, setBooks] = useState<BookSummary[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    listBooks()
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

  return (
    <section className={styles.books}>
      <h2>作った絵本</h2>
      {failed ? (
        <p className={styles.error} role="alert">
          絵本の一覧を読み込めませんでした。サーバーの状態を確かめてください
        </p>
      ) : books === null ? (
        <p className={styles.note}>読み込んでいます</p>
      ) : books.length === 0 ? (
        <p className={styles.note}>
          まだ絵本がありません。<Link to="/">新しい絵本</Link>
        </p>
      ) : (
        <ul className={styles.list} aria-label="作った絵本">
          {books.map((book) => (
            <li key={book.id}>
              <BookCard book={book} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default BooksPage
