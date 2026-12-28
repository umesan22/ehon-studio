import type { RegenerateTarget } from '@/types'
import styles from '@/components/RegenerateMenu/RegenerateMenu.module.scss'

type Props = {
  hasAudio: boolean
  disabled?: boolean
  onSelect: (target: RegenerateTarget) => void
}

function RegenerateMenu({ hasAudio, disabled = false, onSelect }: Props) {
  const items: { target: RegenerateTarget; label: string }[] = [
    { target: 'image', label: '絵を作り直す' },
    { target: 'image_prompt', label: '本文に合わせて絵を作り直す' },
    { target: 'text', label: '文字を入れ直す' },
    { target: 'audio', label: hasAudio ? '読み上げを作り直す' : '読み上げを追加する' },
    { target: 'all', label: 'あらすじに沿って本文から作り直す' },
  ]

  return (
    <menu className={styles.menu} aria-label="作り直し">
      {items.map(({ target, label }) => (
        <li key={target}>
          <button type="button" disabled={disabled} onClick={() => onSelect(target)}>
            {label}
          </button>
        </li>
      ))}
    </menu>
  )
}

export default RegenerateMenu
