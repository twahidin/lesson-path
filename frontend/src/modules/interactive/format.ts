/** Time on screen: whole minutes, or seconds under one. */
export const spent = (seconds: number) => (seconds >= 60 ? `${Math.floor(seconds / 60)} min` : `${seconds} s`)

/** A figure as a teacher reads it: at most one decimal place. */
export const figure = (n: number) => String(Math.round(n * 10) / 10)
