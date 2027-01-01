import { motion, useReducedMotion } from 'framer-motion'
import { Landmark, MapPin, Quote } from 'lucide-react'
import CircuitBackdrop from './CircuitBackdrop.jsx'

const EASE = [0.16, 1, 0.3, 1]

// First homepage section: the college and the CSE (AI & ML) department that SLTC grew out of.
// The official college emblem is shown as supplied (only its screenshot border was trimmed).
// `guide` (GITA, the student guide) fills the column under the emblem on wide screens.
export default function CollegeIntro({ guide = null }) {
  const reduce = useReducedMotion()
  const rise = (delay, y = 22) => ({
    initial: reduce ? false : { opacity: 0, y },
    whileInView: { opacity: 1, y: 0 },
    viewport: { once: true, amount: 0.2 },
    transition: { duration: 0.8, delay, ease: EASE },
  })

  return (
    <section className="college-intro" id="top" aria-labelledby="college-intro-title">
      <div className="college-intro-orb college-intro-orb-navy" aria-hidden="true" />
      <div className="college-intro-orb college-intro-orb-gold" aria-hidden="true" />
      <CircuitBackdrop variant="intro" />

      <div className="college-intro-inner">
        <motion.div
          className="college-emblem-stage"
          initial={reduce ? false : { opacity: 0, scale: 0.9, y: 24 }}
          whileInView={{ opacity: 1, scale: 1, y: 0 }}
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 1.05, ease: EASE }}
        >
          <span className="college-emblem-orbit college-emblem-orbit-outer" aria-hidden="true" />
          <span className="college-emblem-orbit college-emblem-orbit-inner" aria-hidden="true">
            <i />
          </span>
          <div className="college-emblem-frame">
            <img
              src="/assets/gitamw-college-emblem.png"
              alt="Official emblem of Gouthami Institute of Technology and Management for Women"
              width="670"
              height="668"
              decoding="async"
            />
          </div>
        </motion.div>

        <div className="college-intro-copy">
          <motion.p className="college-intro-eyebrow" {...rise(0.05, 14)}>
            <span className="college-intro-eyebrow-line" aria-hidden="true" />
            Department Introduction
          </motion.p>

          <motion.h2 id="college-intro-title" {...rise(0.12)}>
            Department of Computer Science and Engineering <em>(AI &amp; ML)</em>
          </motion.h2>

          <motion.div className="college-intro-institution" {...rise(0.2, 16)}>
            <Landmark size={22} aria-hidden="true" />
            <p>
              Gouthami Institute of Technology and Management for Women
              <span className="college-intro-tags">
                <span>Autonomous</span>
                <span><MapPin size={15} aria-hidden="true" />Proddatur</span>
              </span>
            </p>
          </motion.div>

          <motion.p className="college-intro-tagline" {...rise(0.28, 16)}>
            <Quote size={26} aria-hidden="true" />
            <span>Where curiosity meets intelligence, <em>innovation begins.</em></span>
          </motion.p>

          <motion.div className="college-intro-body" {...rise(0.36, 18)}>
            <p>
              The Department of Computer Science and Engineering (Artificial Intelligence &amp; Machine Learning) encourages students to explore emerging technologies, develop problem-solving abilities and transform innovative ideas into practical solutions.
            </p>
            <p>
              With the encouragement and support of our respected Head of the Department and college leadership, our students are getting opportunities to learn beyond the classroom, collaborate, experiment and build meaningful technical initiatives.
            </p>
            <p className="college-intro-origin">
              SLTC was initiated by students from the CSE (AI &amp; ML) Department with the vision of creating a collaborative technical environment where students can learn from one another, share knowledge, build projects and grow together. What started as a student initiative is intended to become a continuing community, with future batches and juniors taking responsibility for carrying it forward.
            </p>
          </motion.div>
        </div>

        {guide && (
          <motion.div className="college-intro-guide" {...rise(0.15, 26)}>
            {guide}
          </motion.div>
        )}
      </div>

      <div className="college-intro-bridge" aria-hidden="true"><span /></div>
    </section>
  )
}
