import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, bookFileUrl, deleteBook, listBooks } from '@/api/books'
import DeleteBookDialog from '@/components/DeleteBookDialog/DeleteBookDialog'
import type { BookSummary, BookSummaryStatus } from '@/types'
import styles from '@/pages/BooksPage/BooksPage.module.scss'

const STATUS_TEXT: Partial<Record<BookSummaryStatus, string>> = {
  draft: 'あらすじの確認中',
  making: '作っています',
  failed: 'うまく作れなかったページがあります',
  canceled: '作るのをやめたページがあります',
}

const DATE_FORMAT = new Intl.DateTimeFormat('ja-JP', { year: 'numeric', month: 'long', day: 'numeric' })

// null when the value is not a date, so one bad book does not break the list.
function formatDate(value: string): string | null {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : DATE_FORMAT.format(date)
}

// A draft whose synopsis is written by hand may have neither a title nor a theme yet.
function bookTitle(book: BookSummary): string {
  return book.title || book.request_text || '題名のない絵本'
}

// A draft opens its synopsis, to be checked before its pages are made.
function bookPath(book: BookSummary): string {
  const path = `/books/${encodeURIComponent(book.id)}`
  return book.status === 'draft' ? `${path}/synopsis` : path
}

function BookCard({ book }: { book: BookSummary }) {
  const status = STATUS_TEXT[book.status]
  const createdOn = formatDate(book.created_at)
  return (
    <Link className={styles.card} to={bookPath(book)}>
      {book.cover ? (
        <img className={styles.cover} src={bookFileUrl(book.id, book.cover, 0)} alt="" />
      ) : (
        <div className={styles.cover} data-empty="true" />
      )}
      <span className={styles.title}>{bookTitle(book)}</span>
      <span className={styles.meta}>
        {/* The pages that are saved: a draft has none yet. */}
        {book.status !== 'draft' && <span>{book.page_count}ページ</span>}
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
  const [target, setTarget] = useState<BookSummary | null>(null)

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

  async function handleDelete(book: BookSummary): Promise<void> {
    try {
      await deleteBook(book.id)
    } catch (error) {
      // Already gone: the same as deleting it now.
      if (!(error instanceof ApiError && error.status === 404)) throw error
    }
    setBooks((prev) => prev?.filter((item) => item.id !== book.id) ?? null)
    setTarget(null)
  }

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
            <li key={book.id} className={styles.item}>
              <BookCard book={book} />
              {/* Beside the card, not in it: a button cannot go inside a link. */}
              <button
                type="button"
                className={styles.delete}
                aria-label={`『${bookTitle(book)}』を削除`}
                disabled={book.status === 'making'}
                onClick={() => setTarget(book)}
              >
                {/* A drawn cross: the × of a font sits off the middle of the circle. */}
                <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
                  <path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      )}
      {target && (
        <DeleteBookDialog
          title={bookTitle(target)}
          onDelete={() => handleDelete(target)}
          onClose={() => setTarget(null)}
        />
      )}
    </section>
  )
}

export default BooksPage
