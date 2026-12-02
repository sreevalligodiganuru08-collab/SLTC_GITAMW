import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, ArrowRight, Pause, Play } from 'lucide-react'

const TYPE_DELAY = 40
const READING_PAUSE = 2600

function TeamPortrait({ member, reduceMotion }) {
  const [failed, setFailed] = useState(false)

  return (
    <div className="team-showcase-portrait-frame">
      <div className="team-showcase-orbit team-showcase-orbit-one" aria-hidden="true" />
      <div className="team-showcase-orbit team-showcase-orbit-two" aria-hidden="true" />
      <span className="team-showcase-spark team-showcase-spark-one" aria-hidden="true" />
      <span className="team-showcase-spark team-showcase-spark-two" aria-hidden="true" />
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={member.photo}
          className="team-showcase-portrait-motion"
          initial={reduceMotion ? { opacity: 0 } : { opacity: 0, rotateY: -32, scale: 0.94, x: -18 }}
          animate={{ opacity: 1, rotateY: 0, scale: 1, x: 0 }}
          exit={reduceMotion ? { opacity: 0 } : { opacity: 0, rotateY: 26, scale: 0.97, x: 20 }}
          transition={{ duration: reduceMotion ? 0.2 : 0.9, ease: [0.22, 1, 0.36, 1] }}
        >
          {!failed ? (
            <motion.img
              className="team-showcase-portrait"
              src={member.photo}
              alt={`${member.name}, ${member.role}`}
              style={{ marginLeft: `${member.portraitOffset || 0}px` }}
              onError={() => setFailed(true)}
              animate={reduceMotion ? undefined : { y: [0, -4, 0], rotateZ: [0, 0.2, 0] }}
              transition={{ duration: 5, repeat: Infinity, ease: 'easeInOut' }}
              draggable="false"
            />
          ) : (
            <div className="team-showcase-image-fallback" role="img" aria-label={`${member.name} portrait unavailable`}>
              <span>{member.name}</span>
            </div>
          )}
        </motion.div>
      </AnimatePresence>
      <div className="team-showcase-platform" aria-hidden="true" />
      <div className="team-showcase-ground-shadow" aria-hidden="true" />
    </div>
  )
}

export default function TeamSection({ members }) {
  const reduceMotion = useReducedMotion()
  const [activeIndex, setActiveIndex] = useState(0)
  const [replayKey, setReplayKey] = useState(0)
  const [typedText, setTypedText] = useState('')
  const [isPlaying, setIsPlaying] = useState(true)
  const [isVisible, setIsVisible] = useState(false)
  const [parallax, setParallax] = useState({ x: 0, y: 0 })
  const sectionRef = useRef(null)
  const member = members[activeIndex]
  const isMessageComplete = typedText.length === member.greeting.length

  useEffect(() => {
    const node = sectionRef.current
    if (!node || typeof IntersectionObserver === 'undefined') {
      setIsVisible(true)
      return undefined
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setIsVisible(true)
        observer.disconnect()
      }
    }, { threshold: 0.15 })
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (reduceMotion) setIsPlaying(false)
  }, [reduceMotion])

  useEffect(() => {
    const next = members[(activeIndex + 1) % members.length]
    const preload = new Image()
    preload.src = next.photo
  }, [activeIndex, members])

  useEffect(() => {
    let position = 0
    setTypedText('')
    if (!isVisible) return undefined
    if (reduceMotion) {
      setTypedText(member.greeting)
      return undefined
    }
    const timer = window.setInterval(() => {
      position += 1
      setTypedText(member.greeting.slice(0, position))
      if (position >= member.greeting.length) window.clearInterval(timer)
    }, TYPE_DELAY)
    return () => window.clearInterval(timer)
  }, [activeIndex, isVisible, member.greeting, reduceMotion, replayKey])

  useEffect(() => {
    if (!isVisible || !isPlaying || reduceMotion || !isMessageComplete) return undefined
    const timer = window.setTimeout(() => {
      setActiveIndex((current) => (current + 1) % members.length)
    }, READING_PAUSE)
    return () => window.clearTimeout(timer)
  }, [activeIndex, isMessageComplete, isPlaying, isVisible, members.length, reduceMotion, replayKey])

  const selectMember = (nextIndex) => {
    setActiveIndex((nextIndex + members.length) % members.length)
    setReplayKey((current) => current + 1)
  }

  const handlePointerMove = (event) => {
    if (reduceMotion || !sectionRef.current) return
    const bounds = sectionRef.current.getBoundingClientRect()
    setParallax({
      x: ((event.clientX - bounds.left) / bounds.width - 0.5) * 8,
      y: ((event.clientY - bounds.top) / bounds.height - 0.5) * 6,
    })
  }

  return (
    <div
      className="team-showcase"
      ref={sectionRef}
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setParallax({ x: 0, y: 0 })}
      style={{ '--team-parallax-x': `${parallax.x}px`, '--team-parallax-y': `${parallax.y}px` }}
    >
      <div className="team-showcase-stage" aria-label="SLTC team introductions">
        <TeamPortrait key={member.photo} member={member} reduceMotion={reduceMotion} />
        <motion.div
          className="team-showcase-copy"
          key={member.name}
          initial={{ opacity: 0, y: reduceMotion ? 0 : 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: reduceMotion ? 0.2 : 0.5, delay: reduceMotion ? 0 : 0.22 }}
        >
          <div className="team-showcase-kicker"><span /> MEET OUR TEAM</div>
          <h3>{member.name}</h3>
          <p className="team-showcase-role">{member.role}</p>
          <div className="team-showcase-message" aria-label={`${member.name}'s greeting`}>
            <span className="team-showcase-wave" aria-hidden="true">👋</span>
            <p aria-live={isMessageComplete ? 'polite' : 'off'}>
              {typedText}
              {!isMessageComplete && <span className="team-showcase-cursor" aria-hidden="true">|</span>}
            </p>
          </div>
        </motion.div>
      </div>

      <div className="team-showcase-controls" aria-label="Team presentation controls">
        <button type="button" className="team-showcase-arrow" onClick={() => selectMember(activeIndex - 1)} aria-label="Previous team member">
          <ArrowLeft size={18} />
        </button>
        <div className="team-showcase-progress" role="group" aria-label="Choose a team member">
          {members.map((item, index) => (
            <button
              key={item.name}
              type="button"
              className={`team-showcase-progress-item${index === activeIndex ? ' active' : ''}`}
              onClick={() => selectMember(index)}
              aria-label={`Show ${item.name}, ${item.role}`}
              aria-current={index === activeIndex ? 'step' : undefined}
            >
              <span />
            </button>
          ))}
        </div>
        <button type="button" className="team-showcase-arrow" onClick={() => selectMember(activeIndex + 1)} aria-label="Next team member">
          <ArrowRight size={18} />
        </button>
        <span className="team-showcase-control-divider" aria-hidden="true" />
        <button
          type="button"
          className="team-showcase-play"
          onClick={() => setIsPlaying((playing) => !playing)}
          aria-label={isPlaying ? 'Pause automatic introductions' : 'Play automatic introductions'}
          aria-pressed={isPlaying}
          disabled={reduceMotion}
        >
          {isPlaying ? <Pause size={15} /> : <Play size={15} />}
          <span>{isPlaying ? 'Pause' : 'Play'}</span>
        </button>
      </div>
      <p className="team-showcase-count">{String(activeIndex + 1).padStart(2, '0')} <span>/</span> {String(members.length).padStart(2, '0')}</p>
    </div>
  )
}
