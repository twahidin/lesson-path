import { useEffect, useState } from 'react'

const clock = (secs: number) => `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`

/** The run's timer as a small tile, counted down from the server's clock. A cue only: nothing
 *  locks when it reaches zero. */
export default function TimerTile({ timer, serverOffsetMs }: {
  timer: { ends_at: string; label: string }
  serverOffsetMs: number
}) {
  const [, setTick] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setTick((n) => n + 1), 500)
    return () => clearInterval(id)
  }, [])
  const left = Math.ceil((Date.parse(timer.ends_at) - (Date.now() + serverOffsetMs)) / 1000)
  return (
    <div className={`timer-tile${left <= 0 ? ' timer-up' : ''}`} role="timer">
      {timer.label && <span className="timer-label">{timer.label}</span>}
      <span className="timer-time">{left <= 0 ? "Time's up" : clock(left)}</span>
    </div>
  )
}
