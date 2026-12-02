import { motion, useReducedMotion } from 'framer-motion'
import { MetallicSltcWordmark } from './SLTCLogoMark.jsx'

export default function ClosingLogoStage() {
  const reduce = useReducedMotion()

  return (
    <motion.div
      className="footer-logo-reveal"
      initial={reduce ? false : { opacity: 0, y: 18, scale: 0.95 }}
      whileInView={{ opacity: 1, y: 0, scale: 1 }}
      viewport={{ once: true, amount: 0.35 }}
      transition={{ duration: 0.85, ease: [0.16, 1, 0.3, 1] }}
    >
      <div className="footer-emblem-halo">
        <img src="/assets/sltc-symbol.png" alt="SLTC Official Emblem" className="footer-hero-emblem" />
      </div>
      <MetallicSltcWordmark compact />
    </motion.div>
  )
}
