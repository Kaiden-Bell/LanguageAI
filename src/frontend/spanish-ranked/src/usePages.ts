import { useEffect, useRef, useState } from 'react'
import { ApiError } from './api'

type Page<T> = { total: number; items: T[] }
type Load<P> = (range: { offset: number; limit: number }, signal?: AbortSignal) => Promise<P>

/** A list loaded a page at a time. `key` says what is listed; a new `refresh` reads the same stretch again. */
export function usePages<T, P extends Page<T>>(load: Load<P>, key: string, { size, max, refresh, failed }: {
  size: number
  /** The most the server gives at once. */
  max: number
  refresh: number
  failed: string
}) {
  const [page, setPage] = useState<P | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const latest = useRef({ load, shown: 0, key: null as string | null })
  useEffect(() => {
    latest.current.load = load
    latest.current.shown = page?.items.length ?? 0
  })

  useEffect(() => {
    const now = latest.current
    const again = now.key === key
    const controller = new AbortController()
    // Only typing is worth waiting for; the first page and a refresh come at once.
    const timer = setTimeout(() => {
      now.load({ offset: 0, limit: again ? Math.min(max, Math.max(size, now.shown)) : size }, controller.signal)
        .then((p) => {
          now.key = key
          setPage(p)
          setError(null)
        })
        .catch((err) => {
          if (err.name !== 'AbortError') setError(err instanceof ApiError ? err.message : failed)
        })
    }, now.key !== null && !again ? 250 : 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [key, refresh, size, max, failed])

  async function more() {
    if (!page) return
    const asked = latest.current.key
    setLoadingMore(true)
    try {
      const next = await load({ offset: page.items.length, limit: size })
      if (asked === latest.current.key) setPage({ ...next, items: [...page.items, ...next.items] })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : failed)
    }
    setLoadingMore(false)
  }

  return { page, error, more, loadingMore, hasMore: !!page && page.items.length < page.total }
}
