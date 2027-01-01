import { motion, useReducedMotion } from 'framer-motion'
import TiltGlassCard from './TiltGlassCard.jsx'

function CoursesVisual3D({ reduce }) {
  return (
    <div className="act3d-stage" aria-hidden="true">
      <div className="act3d-glow act3d-glow-gold" />
      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-base"
        animate={reduce ? undefined : { y: [0, -4, 0] }}
        transition={{ duration: 4.2, repeat: Infinity, ease: 'easeInOut' }}
      >
        <defs>
          <linearGradient id="cBookNavyL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#1B427E" />
            <stop offset="100%" stopColor="#071B3A" />
          </linearGradient>
          <linearGradient id="cGoldL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#EAC66D" />
            <stop offset="100%" stopColor="#C99A35" />
          </linearGradient>
        </defs>
        <path d="M24 85 L70 100 L116 85 L116 95 L70 110 L24 95 Z" fill="#102A52" stroke="#C99A35" strokeOpacity="0.45" strokeWidth="1" />
        <path d="M24 85 L70 69 L116 85 L70 100 Z" fill="url(#cBookNavyL)" />
        <path d="M22 52 C42 46, 58 50, 70 60 C82 50, 98 46, 118 52 L114 78 C96 72, 82 76, 70 84 C58 76, 44 72, 26 78 Z" fill="url(#cBookNavyL)" stroke="url(#cGoldL)" strokeWidth="1.7" />
        <path d="M27 48 C44 42, 58 46, 70 56 C82 46, 96 42, 113 48 L109 71 C94 65, 81 69, 70 77 C59 69, 46 65, 31 71 Z" fill="#FFFEFA" />
        <path d="M70 56 L70 77" stroke="#C99A35" strokeWidth="2.4" strokeLinecap="round" />
        <path d="M84 44 L92 44 L92 67 L88 63 L84 67 Z" fill="url(#cGoldL)" />
      </motion.svg>

      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-front"
        animate={reduce ? undefined : { y: [0, -7, 0], rotateZ: [0, 2, 0] }}
        transition={{ duration: 3.6, repeat: Infinity, ease: 'easeInOut' }}
      >
        <polygon points="70,12 83,26 70,40 57,26" fill="url(#cGoldL)" stroke="#102A52" strokeOpacity="0.25" strokeWidth="1" />
        <circle cx="38" cy="30" r="3" fill="#C99A35" />
        <circle cx="104" cy="28" r="2.4" fill="#102A52" />
        <line x1="39" y1="54" x2="58" y2="57" stroke="#102A52" strokeWidth="2" strokeLinecap="round" opacity="0.55" />
        <line x1="39" y1="61" x2="56" y2="63" stroke="#C99A35" strokeWidth="2" strokeLinecap="round" opacity="0.7" />
      </motion.svg>
    </div>
  )
}

function BootcampsVisual3D({ reduce }) {
  return (
    <div className="act3d-stage" aria-hidden="true">
      <div className="act3d-glow act3d-glow-blue" />
      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-base"
        animate={reduce ? undefined : { y: [0, -4, 0] }}
        transition={{ duration: 4.4, repeat: Infinity, ease: 'easeInOut' }}
      >
        <defs>
          <linearGradient id="bScreenL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#1B427E" />
            <stop offset="100%" stopColor="#071B3A" />
          </linearGradient>
          <linearGradient id="bGoldL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#EAC66D" />
            <stop offset="100%" stopColor="#C99A35" />
          </linearGradient>
        </defs>
        <rect x="30" y="28" width="80" height="50" rx="6" fill="url(#bScreenL)" stroke="#C99A35" strokeOpacity="0.6" strokeWidth="1.4" />
        <rect x="35" y="33" width="70" height="40" rx="3" fill="#0A2044" />
        <path d="M18 82 L30 78 L110 78 L122 82 L116 90 L24 90 Z" fill="#102A52" stroke="url(#bGoldL)" strokeWidth="1.3" />
        <rect x="58" y="83" width="24" height="3" rx="1.5" fill="#EAC66D" />
        <line x1="42" y1="42" x2="66" y2="42" stroke="#EAC66D" strokeWidth="2.5" strokeLinecap="round" />
        <line x1="42" y1="49" x2="86" y2="49" stroke="#EAF1FA" strokeWidth="2" strokeLinecap="round" opacity="0.85" />
        <line x1="48" y1="56" x2="78" y2="56" stroke="#60A5FA" strokeWidth="2" strokeLinecap="round" />
        <line x1="42" y1="63" x2="64" y2="63" stroke="#EAC66D" strokeWidth="2" strokeLinecap="round" />
      </motion.svg>

      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-front"
        animate={reduce ? undefined : { y: [0, -7, 0], x: [0, 2, 0] }}
        transition={{ duration: 3.5, repeat: Infinity, ease: 'easeInOut' }}
      >
        <rect x="74" y="14" width="46" height="28" rx="6" fill="#FFFEFA" stroke="#C99A35" strokeWidth="1.5" />
        <circle cx="82" cy="21" r="1.8" fill="#C99A35" />
        <circle cx="88" cy="21" r="1.8" fill="#102A52" />
        <path d="M84 32 L88 28.5 L84 25" fill="none" stroke="#102A52" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        <line x1="93" y1="31" x2="109" y2="31" stroke="#C99A35" strokeWidth="2.2" strokeLinecap="round" />
      </motion.svg>
    </div>
  )
}

function HackathonsVisual3D({ reduce }) {
  return (
    <div className="act3d-stage" aria-hidden="true">
      <div className="act3d-glow act3d-glow-gold" />
      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-base"
        animate={reduce ? undefined : { y: [0, -4, 0] }}
        transition={{ duration: 4.1, repeat: Infinity, ease: 'easeInOut' }}
      >
        <defs>
          <linearGradient id="hGoldL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#EAC66D" />
            <stop offset="100%" stopColor="#C99A35" />
          </linearGradient>
        </defs>
        <path d="M22 83 L36 74 L104 74 L118 83 L106 94 L34 94 Z" fill="#102A52" stroke="#C99A35" strokeWidth="1.3" />
        <rect x="36" y="42" width="68" height="34" rx="5" fill="#071B3A" stroke="#C99A35" strokeOpacity="0.55" strokeWidth="1.3" />
        <ellipse cx="70" cy="52" rx="46" ry="15" fill="none" stroke="#C99A35" strokeOpacity="0.45" strokeWidth="1.3" transform="rotate(-14 70 52)" />
      </motion.svg>

      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-front"
        animate={reduce ? undefined : { y: [0, -8, 0], scale: [1, 1.03, 1] }}
        transition={{ duration: 3.4, repeat: Infinity, ease: 'easeInOut' }}
      >
        <path d="M54 34 L43 44 L54 54" fill="none" stroke="url(#hGoldL)" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        <path d="M86 34 L97 44 L86 54" fill="none" stroke="url(#hGoldL)" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        <line x1="74" y1="30" x2="66" y2="58" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" />
        <path d="M70 10 L73 18 L81 21 L73 24 L70 32 L67 24 L59 21 L67 18 Z" fill="#C99A35" />
        <circle cx="109" cy="36" r="2.6" fill="#102A52" />
        <circle cx="31" cy="40" r="2.6" fill="#C99A35" />
      </motion.svg>
    </div>
  )
}

function MentoringVisual3D({ reduce }) {
  return (
    <div className="act3d-stage" aria-hidden="true">
      <div className="act3d-glow act3d-glow-blue" />
      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-base"
        animate={reduce ? undefined : { y: [0, -3, 0] }}
        transition={{ duration: 4.5, repeat: Infinity, ease: 'easeInOut' }}
      >
        <path d="M70 32 L38 74 L102 74 Z" fill="none" stroke="#C99A35" strokeOpacity="0.72" strokeWidth="1.7" />
        <line x1="70" y1="32" x2="70" y2="74" stroke="#102A52" strokeOpacity="0.35" strokeWidth="1.3" strokeDasharray="3 3" />
        <circle cx="70" cy="60" r="34" fill="none" stroke="#102A52" strokeOpacity="0.22" strokeWidth="1.2" />
      </motion.svg>

      <motion.svg
        viewBox="0 0 140 120"
        className="act3d-layer act3d-front"
        animate={reduce ? undefined : { y: [0, -7, 0] }}
        transition={{ duration: 3.8, repeat: Infinity, ease: 'easeInOut' }}
      >
        <defs>
          <linearGradient id="mGoldL" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#EAC66D" />
            <stop offset="100%" stopColor="#C99A35" />
          </linearGradient>
        </defs>
        <circle cx="70" cy="30" r="14" fill="#102A52" stroke="url(#mGoldL)" strokeWidth="2.2" />
        <circle cx="70" cy="27" r="4" fill="#EAC66D" />
        <path d="M62 38 C64 34, 76 34, 78 38" fill="none" stroke="#FFFFFF" strokeWidth="2" strokeLinecap="round" />

        <circle cx="38" cy="76" r="12" fill="#FFFEFA" stroke="#102A52" strokeWidth="1.8" />
        <circle cx="38" cy="73" r="3.4" fill="#102A52" />
        <path d="M31 83 C33 79.5, 43 79.5, 45 83" fill="none" stroke="#C99A35" strokeWidth="1.8" strokeLinecap="round" />

        <circle cx="102" cy="76" r="12" fill="#FFFEFA" stroke="#102A52" strokeWidth="1.8" />
        <circle cx="102" cy="73" r="3.4" fill="#102A52" />
        <path d="M95 83 C97 79.5, 107 79.5, 109 83" fill="none" stroke="#C99A35" strokeWidth="1.8" strokeLinecap="round" />

        <circle cx="70" cy="60" r="5.5" fill="url(#mGoldL)" />
      </motion.svg>
    </div>
  )
}

const visualMap = {
  courses: CoursesVisual3D,
  bootcamps: BootcampsVisual3D,
  hackathons: HackathonsVisual3D,
  mentoring: MentoringVisual3D,
}

// The same illustrations, reused as the orbiting "planets" around the hero logo.
export function ActivityVisual({ id, reduce }) {
  const Visual = visualMap[id] || CoursesVisual3D
  return <Visual reduce={reduce} />
}

export default function ActivityCard3D({ activity, index, isActive, onActivate }) {
  const reduce = useReducedMotion()
  const Visual = visualMap[activity.id] || CoursesVisual3D

  return (
    <TiltGlassCard
      delay={index * 0.08}
      maxTilt={9}
      className={`activity-card-3d surface-${activity.surface} ${isActive ? 'is-active' : ''}`}
      onHoverChange={(hovering) => onActivate(hovering ? index : null)}
    >
      <div className="activity-card-inner">
        <div className="activity-badge">{activity.highlight}</div>
        <Visual reduce={reduce} />
        <h3>{activity.title}</h3>
        <p>{activity.description}</p>
        <div className="activity-gold-bar" />
      </div>
    </TiltGlassCard>
  )
}
