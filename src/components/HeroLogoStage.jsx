import {
  motion,
  useMotionValue,
  useReducedMotion,
  useScroll,
  useSpring,
  useTransform,
} from 'framer-motion'

export default function HeroLogoStage() {
  const reduce = useReducedMotion()
  const mouseX = useMotionValue(0)
  const mouseY = useMotionValue(0)
  const { scrollY: pageScrollY } = useScroll()

  const rotateX = useSpring(useTransform(mouseY, [-0.5, 0.5], [6, -6]), {
    stiffness: 120,
    damping: 22,
  })
  const rotateY = useSpring(useTransform(mouseX, [-0.5, 0.5], [-8, 8]), {
    stiffness: 120,
    damping: 22,
  })
  const scrollY = useSpring(useTransform(pageScrollY, [0, 420], [0, -4]), {
    stiffness: 80,
    damping: 24,
  })

  const handlePointerMove = (event) => {
    if (reduce || event.pointerType === 'touch') return

    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || !rect.height) return

    mouseX.set((event.clientX - rect.left) / rect.width - 0.5)
    mouseY.set((event.clientY - rect.top) / rect.height - 0.5)
  }

  const handlePointerLeave = () => {
    mouseX.set(0)
    mouseY.set(0)
  }

  return (
    <motion.div
      className="hero-logo-stage"
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      style={reduce ? undefined : { rotateX, rotateY, y: scrollY, transformStyle: 'preserve-3d' }}
      whileHover={reduce ? undefined : { scale: 1.025, z: 14 }}
      transition={{ type: 'spring', stiffness: 120, damping: 18 }}
    >
      <motion.div
        className="hero-logo-float"
        animate={reduce ? undefined : { y: [0, -6, 0] }}
        transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut', delay: 0.8 }}
      >
        <motion.img
          src="/assets/sltc-primary-logo.png"
          alt="SLTC — Student-Led Tech Community: Learn, Share, Build, Grow"
          className="hero-official-logo"
          initial={reduce ? false : { opacity: 0, y: 12, scale: 0.94, rotateX: 6 }}
          animate={{ opacity: 1, y: 0, scale: 1, rotateX: 0 }}
          transition={{ duration: 1, delay: 0.12, ease: [0.16, 1, 0.3, 1] }}
        />
      </motion.div>
    </motion.div>
  )
}