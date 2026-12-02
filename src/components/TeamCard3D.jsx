import { motion, useReducedMotion } from 'framer-motion'
import TiltGlassCard from './TiltGlassCard.jsx'

export default function TeamCard3D({ member, index }) {
  const reduce = useReducedMotion()

  return (
    <TiltGlassCard delay={index * 0.07} maxTilt={8} className="team-card-3d">
      <motion.div
        className="team-card-float"
        animate={reduce ? undefined : { y: [0, index % 2 === 0 ? -4 : 4, 0] }}
        transition={{ duration: 4.8 + index * 0.35, repeat: Infinity, ease: 'easeInOut' }}
      >
        <div className={`team-avatar team-avatar-${member.accent}`}>
          {member.photo ? (
            <motion.img
              src={member.photo}
              alt={member.name}
              className="team-photo"
              initial={reduce ? false : { scale: 1.07, opacity: 0 }}
              whileInView={{ scale: 1, opacity: 1 }}
              viewport={{ once: true }}
              transition={{ duration: 0.7, delay: index * 0.07 }}
            />
          ) : (
            <motion.span
              className="team-initials"
              initial={reduce ? false : { scale: 0.85, opacity: 0 }}
              whileInView={{ scale: 1, opacity: 1 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6, delay: index * 0.07 }}
            >
              {member.initials}
            </motion.span>
          )}
          <div className="team-avatar-ring" aria-hidden="true" />
        </div>

        <div className="team-card-meta">
          <h3>{member.name}</h3>
          <p>{member.role}</p>
        </div>
      </motion.div>
    </TiltGlassCard>
  )
}
