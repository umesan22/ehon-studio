import { useNavigate } from 'react-router'
import { createBook, deleteBook, generateBook, planDraft } from '@/api/books'
import BookForm, { type BookFormMode } from '@/components/BookForm/BookForm'
import type { BookPageState } from '@/pages/BookPage/BookPage'
import type { CreateBookRequest, JobResponse } from '@/types'
import styles from '@/pages/NewBookPage/NewBookPage.module.scss'

function NewBookPage() {
  const navigate = useNavigate()

  async function handleSubmit(request: CreateBookRequest, mode: BookFormMode): Promise<void> {
    const book = await createBook(request)
    const path = `/books/${encodeURIComponent(book.id)}`
    if (mode === 'write') {
      await navigate(`${path}/synopsis`)
      return
    }
    let job: JobResponse
    try {
      job = mode === 'plan' ? await planDraft(book.id) : await generateBook(book.id)
    } catch (error) {
      // Do not leave a book without pages behind. The job error is the one to report.
      await deleteBook(book.id).catch(() => undefined)
      throw error
    }
    const started: BookPageState = { jobId: job.job_id }
    await navigate(mode === 'plan' ? `${path}/synopsis` : path, { state: started })
  }

  return (
    <section className={styles.newBook}>
      <h2>新しい絵本</h2>
      <BookForm onSubmit={handleSubmit} />
    </section>
  )
}

export default NewBookPage
