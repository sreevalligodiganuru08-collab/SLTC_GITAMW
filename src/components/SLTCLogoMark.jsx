import { motion, useReducedMotion } from 'framer-motion'

/**
 * Bright white/silver metallic SLTC wordmark with crisp metallic gold outlines
 * and subtle deep-navy 3D bevel depth for light studio backgrounds.
 */
export function MetallicSltcWordmark({ animateLetters = false, compact = false }) {
  const reduce = useReducedMotion()
  const shouldAnimate = animateLetters && !reduce

  const letterVariant = (idx) => ({
    hidden: shouldAnimate
      ? { opacity: 0, y: 22, scale: 0.86, rotateX: 34 }
      : { opacity: 1, y: 0, scale: 1, rotateX: 0 },
    visible: {
      opacity: 1,
      y: 0,
      scale: 1,
      rotateX: 0,
      transition: {
        duration: 0.7,
        delay: shouldAnimate ? 0.92 + idx * 0.1 : 0,
        ease: [0.16, 1, 0.3, 1],
      },
    },
  })

  return (
    <div className={`sltc-wordmark-wrap ${compact ? 'is-compact' : ''}`}>
      <svg viewBox="0 0 540 96" className="sltc-wordmark-svg" role="img" aria-label="SLTC">
        <defs>
          <linearGradient id="sltcSilverLightFace" x1="0%" y1="0%" x2="8%" y2="100%">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="35%" stopColor="#F5F8FD" />
            <stop offset="56%" stopColor="#DCE6F5" />
            <stop offset="76%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#E6EEF9" />
          </linearGradient>

          <linearGradient id="sltcGoldOutline" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#EAC66D" />
            <stop offset="48%" stopColor="#C99A35" />
            <stop offset="100%" stopColor="#EAC66D" />
          </linearGradient>

          <linearGradient id="sltcNavyBevel" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#102A52" />
            <stop offset="100%" stopColor="#071B3A" />
          </linearGradient>

          <filter id="sltcLightShadow" x="-10%" y="-15%" width="120%" height="145%">
            <feDropShadow dx="0" dy="5" stdDeviation="4" floodColor="#102A52" floodOpacity="0.22" />
            <feDropShadow dx="0" dy="0" stdDeviation="5" floodColor="#EAC66D" floodOpacity="0.32" />
          </filter>
        </defs>

        <g filter="url(#sltcLightShadow)">
          {/* S */}
          <motion.g variants={letterVariant(0)} initial="hidden" animate="visible">
            <path
              d="M52 14 H142 L129 31 H57 C47 31 43 34 43 39 C43 44 48 46 58 46 H103 C124 46 135 53 135 66 C135 79 123 86 101 86 H18 L31 69 H99 C109 69 114 66 114 61 C114 56 109 54 98 54 H54 C33 54 22 47 22 34 C22 21 34 14 52 14 Z"
              transform="translate(0, 4.5)"
              fill="url(#sltcNavyBevel)"
            />
            <path
              d="M52 14 H142 L129 31 H57 C47 31 43 34 43 39 C43 44 48 46 58 46 H103 C124 46 135 53 135 66 C135 79 123 86 101 86 H18 L31 69 H99 C109 69 114 66 114 61 C114 56 109 54 98 54 H54 C33 54 22 47 22 34 C22 21 34 14 52 14 Z"
              fill="url(#sltcSilverLightFace)"
              stroke="url(#sltcGoldOutline)"
              strokeWidth="3.2"
              strokeLinejoin="round"
            />
          </motion.g>

          {/* L with signature metallic gold corner accent */}
          <motion.g variants={letterVariant(1)} initial="hidden" animate="visible">
            <path
              d="M161 14 H185 V63 C185 67 188 69 193 69 H258 L245 86 H189 C171 86 161 77 161 60 Z"
              transform="translate(0, 4.5)"
              fill="url(#sltcNavyBevel)"
            />
            <path
              d="M161 14 H185 V63 C185 67 188 69 193 69 H258 L245 86 H189 C171 86 161 77 161 60 Z"
              fill="url(#sltcSilverLightFace)"
              stroke="url(#sltcGoldOutline)"
              strokeWidth="3.2"
              strokeLinejoin="round"
            />
            <polygon points="161,14 185,14 161,38" fill="url(#sltcGoldOutline)" />
          </motion.g>

          {/* T */}
          <motion.g variants={letterVariant(2)} initial="hidden" animate="visible">
            <path
              d="M276 14 H396 L383 31 H345 V86 H321 V31 H263 Z"
              transform="translate(0, 4.5)"
              fill="url(#sltcNavyBevel)"
            />
            <path
              d="M276 14 H396 L383 31 H345 V86 H321 V31 H263 Z"
              fill="url(#sltcSilverLightFace)"
              stroke="url(#sltcGoldOutline)"
              strokeWidth="3.2"
              strokeLinejoin="round"
            />
          </motion.g>

          {/* C */}
          <motion.g variants={letterVariant(3)} initial="hidden" animate="visible">
            <path
              d="M446 14 H522 L509 31 H449 C430 31 419 38 419 50 C419 62 430 69 449 69 H509 L522 86 H446 C414 86 396 73 396 50 C396 27 414 14 446 14 Z"
              transform="translate(0, 4.5)"
              fill="url(#sltcNavyBevel)"
            />
            <path
              d="M446 14 H522 L509 31 H449 C430 31 419 38 419 50 C419 62 430 69 449 69 H509 L522 86 H446 C414 86 396 73 396 50 C396 27 414 14 446 14 Z"
              fill="url(#sltcSilverLightFace)"
              stroke="url(#sltcGoldOutline)"
              strokeWidth="3.2"
              strokeLinejoin="round"
            />
          </motion.g>
        </g>
      </svg>

      <motion.div
        className="sltc-wordmark-sub"
        initial={shouldAnimate ? { opacity: 0, y: 10 } : false}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, delay: shouldAnimate ? 1.4 : 0 }}
      >
        STUDENT-LED TECH COMMUNITY
      </motion.div>

      {!compact && (
        <motion.div
          className="sltc-pillars"
          initial={shouldAnimate ? { opacity: 0, scaleX: 0.85 } : false}
          animate={{ opacity: 1, scaleX: 1 }}
          transition={{ duration: 0.6, delay: shouldAnimate ? 1.58 : 0 }}
        >
          <span className="pillar-rule" />
          <span>LEARN</span>
          <i />
          <span>SHARE</span>
          <i />
          <span>BUILD</span>
          <i />
          <span>GROW</span>
          <span className="pillar-rule" />
        </motion.div>
      )}
    </div>
  )
}
