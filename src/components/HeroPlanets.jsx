import { useLayoutEffect, useRef } from 'react'
import { useReducedMotion } from 'framer-motion'
import { activities } from '../data/siteContent.js'
import { ActivityVisual } from './ActivityCard3D.jsx'

// Radians per second. The angle decreases, which on screen (y pointing down) is anticlockwise.
const SPEED = 0.12
const START = -Math.PI / 2 // first symbol at the top

// The four activity symbols orbiting the hero logo like planets, on one circle drawn just
// outside the white logo disc (its size comes from the CSS variables on .hero-art, so the
// symbols never enter the disc). All four share one angle and move in one direction, a quarter
// turn apart. Labels sit on the outer side of their symbol and show only near the top and
// bottom of the orbit, where they have room and cannot cover the logo or the hero text.
export default function HeroPlanets() {
  const reduce = useReducedMotion()
  const orbitRef = useRef(null)
  const planetRefs = useRef([])
  const labelRefs = useRef([])

  useLayoutEffect(() => {
    const orbit = orbitRef.current
    if (!orbit) return undefined

    let radius = orbit.offsetWidth / 2
    let angle = START
    let frame = 0
    let last = 0
    let visible = true
    const step = (Math.PI * 2) / activities.length

    const place = () => {
      planetRefs.current.forEach((planet, index) => {
        if (!planet) return
        const a = angle + index * step
        const cos = Math.cos(a)
        const sin = Math.sin(a)
        planet.style.transform = `translate(-50%, -50%) translate(${(cos * radius).toFixed(1)}px, ${(sin * radius).toFixed(1)}px)`
        const label = labelRefs.current[index]
        if (!label) return
        label.dataset.side = sin < 0 ? 'above' : 'below'
        label.style.opacity = Math.max(0, Math.min(1, (Math.abs(sin) - 0.35) / 0.2)).toFixed(2)
      })
    }

    const tick = (time) => {
      const dt = last ? Math.min((time - last) / 1000, 0.1) : 0
      last = time
      angle -= dt * SPEED
      place()
      frame = requestAnimationFrame(tick)
    }

    const start = () => {
      if (reduce || !visible || frame) return
      last = 0
      frame = requestAnimationFrame(tick)
    }

    const stop = () => {
      cancelAnimationFrame(frame)
      frame = 0
    }

    place()
    start()

    const resize = new ResizeObserver(() => {
      radius = orbit.offsetWidth / 2
      place()
    })
    resize.observe(orbit)

    // Pause the loop while the hero is scrolled out of view.
    const watch = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting
      if (visible) start()
      else stop()
    })
    watch.observe(orbit)

    return () => {
      stop()
      resize.disconnect()
      watch.disconnect()
    }
  }, [reduce])

  return (
    <div className="hero-orbit-layer" ref={orbitRef} aria-hidden="true">
      <span className="hero-orbit-ring" />
      {activities.map((activity, index) => (
        <div
          key={activity.id}
          className={`hero-planet hero-planet-${activity.id}`}
          ref={(node) => { planetRefs.current[index] = node }}
        >
          <span className="hero-planet-disc">
            <ActivityVisual id={activity.id} reduce={reduce} />
          </span>
          <span
            className="hero-planet-label"
            ref={(node) => { labelRefs.current[index] = node }}
          >
            {activity.title}
          </span>
        </div>
      ))}
    </div>
  )
}
