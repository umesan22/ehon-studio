import { useNavigate } from 'react-router'
import { createBook, deleteBook, generateBook } from '@/api/books'
import BookForm from '@/components/BookForm/BookForm'
import type { BookPageState } from '@/pages/BookPage/BookPage'
import type { CreateBookRequest } from '@/types'
import styles from '@/pages/NewBookPage/NewBookPage.module.scss'

function NewBookPage() {
  const navigate = useNavigate()

  async function handleSubmit(request: CreateBookRequest): Promise<void> {
    const book = await createBook(request)
    let started: BookPageState
    try {
      const { job_id } = await generateBook(book.id)
      started = { jobId: job_id }
    } catch (error) {
      // Do not leave a book without pages behind. The generate error is the one to report.
      await deleteBook(book.id).catch(() => undefined)
      throw error
    }
    await navigate(`/books/${encodeURIComponent(book.id)}`, { state: started })
  }

  return (
    <section className={styles.newBook}>
      <h2>新しい絵本</h2>
      <BookForm onSubmit={handleSubmit} />
    </section>
  )
}

export default NewBookPage
