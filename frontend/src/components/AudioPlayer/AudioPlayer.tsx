import { useRef, useState } from 'react'
import styles from '@/components/AudioPlayer/AudioPlayer.module.scss'

type Props = {
  src: string
}

function AudioPlayer({ src }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null)
  // The src being played: a new src stops the audio, so it no longer counts as playing.
  const [playingSrc, setPlayingSrc] = useState<string | null>(null)
  const playing = playingSrc === src

  function stopped(): void {
    setPlayingSrc(null)
  }

  function handleClick(): void {
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
      stopped()
      return
    }
    setPlayingSrc(src)
    audio.play().catch(stopped)
  }

  return (
    <div>
      {/* A new src fires emptied and pauses without a pause event; the end fires pause, then ended. */}
      <audio ref={audioRef} src={src} preload="none" onPause={stopped} onEmptied={stopped} onEnded={stopped} />
      <button type="button" className={styles.button} data-playing={playing} onClick={handleClick}>
        {playing ? '止める' : '読み上げを聞く'}
      </button>
    </div>
  )
}

export default AudioPlayer
