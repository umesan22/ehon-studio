import { useEffect, useState } from 'react'
import { getAppDictionary, putAppDictionary } from '@/api/dictionary'
import DictionaryEditor from '@/components/DictionaryEditor/DictionaryEditor'
import type { DictionaryEntry } from '@/types'
import styles from '@/pages/DictionaryPage/DictionaryPage.module.scss'

function DictionaryPage() {
  const [entries, setEntries] = useState<DictionaryEntry[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    getAppDictionary()
      .then((loaded) => {
        if (active) setEntries(loaded)
      })
      .catch(() => {
        if (active) setFailed(true)
      })
    return () => {
      active = false
    }
  }, [])

  async function handleSave(next: DictionaryEntry[]): Promise<void> {
    setEntries(await putAppDictionary(next))
  }

  return (
    <section className={styles.dictionary}>
      <h2>読み方辞書</h2>
      <p className={styles.lead}>
        登録したことばは、すべての絵本でこの読みで読み上げます。絵本ごとの辞書に同じことばがあれば、そちらを使います
      </p>
      {failed ? (
        <p className={styles.error} role="alert">
          辞書を読み込めませんでした。サーバーの状態を確かめてください
        </p>
      ) : entries === null ? (
        <p className={styles.loading}>読み込んでいます</p>
      ) : (
        <DictionaryEditor entries={entries} onSave={handleSave} />
      )}
    </section>
  )
}

export default DictionaryPage
