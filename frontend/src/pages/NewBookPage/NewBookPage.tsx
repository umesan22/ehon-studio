import { useNavigate } from 'react-router'
import { addPage, createBook, deleteBook } from '../../api/books'
import BookForm from '../../components/BookForm/BookForm'
import type { CreateBookRequest } from '../../types'
import styles from './NewBookPage.module.scss'

function NewBookPage() {
  const navigate = useNavigate()

  async function handleSubmit(request: CreateBookRequest): Promise<void> {
    const book = await createBook(request)
    try {
      await addPage(book.id)
    } catch (error) {
      // Do not leave a book without pages behind. The page error is the one to report.
      await deleteBook(book.id).catch(() => undefined)
      throw error
    }
    await navigate(`/books/${encodeURIComponent(book.id)}`)
  }

  return (
    <section className={styles.newBook}>
      <h2>新しい絵本</h2>
      <BookForm onSubmit={handleSubmit} />
    </section>
  )
}

export default NewBookPage
