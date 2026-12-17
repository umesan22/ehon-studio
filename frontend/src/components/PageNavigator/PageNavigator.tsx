import styles from '@/components/PageNavigator/PageNavigator.module.scss'

type Props = {
  current: number
  total: number
  onMove: (page: number) => void
}

function PageNavigator({ current, total, onMove }: Props) {
  return (
    <nav className={styles.navigator} aria-label="ページ送り">
      <div className={styles.moves}>
        <button type="button" disabled={current <= 1} onClick={() => onMove(current - 1)}>
          前へ
        </button>
        <p className={styles.count} aria-live="polite">
          {Math.min(current, total)} / {total}
        </p>
        <button type="button" disabled={current >= total} onClick={() => onMove(current + 1)}>
          次へ
        </button>
      </div>
    </nav>
  )
}

export default PageNavigator
