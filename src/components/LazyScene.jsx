import { Suspense, useEffect, useRef, useState } from 'react'

/**
 * Defers rendering heavy Three.js Canvas scenes until near the viewport,
 * keeping initial page load crisp while preserving smooth continuous motion.
 */
export default function LazyScene({ children, className = '', eager = false, rootMargin = '320px' }) {
  const hostRef = useRef(null)
  const [inRange, setInRange] = useState(eager)

  useEffect(() => {
    if (eager) return
    const el = hostRef.current
    if (!el || typeof IntersectionObserver === 'undefined') {
      setInRange(true)
      return
    }
    const observer = new IntersectionObserver(
      (entries) => {
        setInRange(entries.some((entry) => entry.isIntersecting))
      },
      { rootMargin }
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [eager, rootMargin])

  return (
    <div ref={hostRef} className={className} aria-hidden="true">
      {inRange ? <Suspense fallback={null}>{children}</Suspense> : null}
    </div>
  )
}

