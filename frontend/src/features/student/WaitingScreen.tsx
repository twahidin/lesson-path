/** Shown when there is no live lesson: before the first one, after one ends, or while the
 *  first snapshot of a lesson that has just started is on its way. */
export default function WaitingScreen({ message }: { message: string }) {
  return (
    <section className="learn-center" aria-live="polite">
      <h1 className="learn-message">{message}</h1>
    </section>
  )
}
