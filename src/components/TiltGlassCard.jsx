import { motion, useMotionTemplate, useMotionValue, useReducedMotion, useSpring, useTransform } from 'framer-motion'

/**
 * Reusable 3D-tilting surface with cursor-tracked metallic gold studio sheen.
 */
export default function TiltGlassCard({
  children,
  className = '',
  maxTilt = 8,
  onHoverChange,
  onClick,
  delay = 0,
}) {
  const reduce = useReducedMotion()
  const mx = useMotionValue(0)
  const my = useMotionValue(0)
  const px = useMotionValue(50)
  const py = useMotionValue(50)

  const rotateX = useSpring(useTransform(my, [-0.5, 0.5], [maxTilt, -maxTilt]), { stiffness: 180, damping: 22 })
  const rotateY = useSpring(useTransform(mx, [-0.5, 0.5], [-maxTilt, maxTilt]), { stiffness: 180, damping: 22 })
  const spotlight = useMotionTemplate`radial-gradient(260px circle at ${px}% ${py}%, rgba(234, 198, 109, 0.24), rgba(16, 42, 82, 0.05) 52%, transparent 78%)`

  const handlePointerMove = (e) => {
    if (reduce) return
    const rect = e.currentTarget.getBoundingClientRect()
    const nx = (e.clientX - rect.left) / rect.width
    const ny = (e.clientY - rect.top) / rect.height
    mx.set(nx - 0.5)
    my.set(ny - 0.5)
    px.set(nx * 100)
    py.set(ny * 100)
  }

  const handlePointerLeave = () => {
    mx.set(0)
    my.set(0)
    px.set(50)
    py.set(50)
    onHoverChange?.(false)
  }

  return (
    <motion.div
      className={`tilt-glass-card ${className}`}
      initial={{ opacity: 0, y: reduce ? 0 : 26 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.15 }}
      transition={{ duration: 0.7, delay, ease: [0.22, 1, 0.36, 1] }}
      whileHover={reduce ? undefined : { y: -7 }}
      onPointerMove={handlePointerMove}
      onPointerEnter={() => onHoverChange?.(true)}
      onPointerLeave={handlePointerLeave}
      onClick={onClick}
      style={reduce ? undefined : { rotateX, rotateY, transformStyle: 'preserve-3d' }}
    >
      <motion.div className="tilt-spotlight" style={{ background: spotlight }} aria-hidden="true" />
      {children}
    </motion.div>
  )
}
