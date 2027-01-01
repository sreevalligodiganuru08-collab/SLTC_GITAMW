import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useMotionValue, useReducedMotion } from 'framer-motion'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  Compass,
  Lightbulb,
  LockKeyhole,
  Sparkles,
  Target,
  UsersRound,
} from 'lucide-react'
import { activities, teamMembers, visionMission } from './data/siteContent.js'
import HeroLogoStage from './components/HeroLogoStage.jsx'
import HeroPlanets from './components/HeroPlanets.jsx'
import CollegeIntro from './components/CollegeIntro.jsx'
import CircuitBackdrop from './components/CircuitBackdrop.jsx'
import { GitaChat, GitaLauncher } from './components/gita/GitaGuide.jsx'
import ClosingLogoStage from './components/ClosingLogoStage.jsx'
import LazyScene from './components/LazyScene.jsx'
import Reveal from './components/Reveal.jsx'
import TiltGlassCard from './components/TiltGlassCard.jsx'
import ActivityCard3D from './components/ActivityCard3D.jsx'
import TeamSection from './components/TeamSection.jsx'
import LoginModal, { PasswordResetPage } from './components/LoginModal.jsx'

const PortalDashboard = lazy(() => import('./components/PortalDashboard.jsx'))
const VerifyCertificatePage = lazy(() => import('./components/certificates/VerifyCertificatePage.jsx'))
const HeroScene3D = lazy(() => import('./components/scenes/HeroScene3D.jsx'))
const AboutScene3D = lazy(() => import('./components/scenes/AboutScene3D.jsx'))
const ActivitiesScene3D = lazy(() => import('./components/scenes/ActivitiesScene3D.jsx'))
const PurposeScene3D = lazy(() => import('./components/scenes/PurposeScene3D.jsx'))
const ClosingScene3D = lazy(() => import('./components/scenes/ClosingScene3D.jsx'))

gsap.registerPlugin(ScrollTrigger)

// A scanned bootcamp session QR opens /?bootcamp_join=CODE. Keep the code through sign-in;
// the portal joins the session once a student is signed in.
const BOOTCAMP_JOIN_KEY = 'sltc-bootcamp-join'
const HACKATHON_INVITE_KEY = 'sltc-hackathon-invite'

export default function App() {
  const location = useLocation()
  const joinCode = new URLSearchParams(location.search).get('bootcamp_join')
  if (joinCode) {
    if (/^[A-Za-z0-9-]{1,16}$/.test(joinCode)) {
      try { sessionStorage.setItem(BOOTCAMP_JOIN_KEY, joinCode) } catch { /* private mode: the code can be typed instead */ }
    }
    return <Navigate to="/portal" replace />
  }
  // An emailed team invitation opens /hackathon-invite/<code>. Keep the code through sign-in;
  // the Hackathons workspace then shows the team it is for and the join form.
  const inviteMatch = location.pathname.match(/^\/hackathon-invite\/([^/]+)\/?$/)
  if (inviteMatch) {
    let code = ''
    try { code = decodeURIComponent(inviteMatch[1]) } catch { code = '' }
    if (/^[A-Za-z0-9_-]{8,120}$/.test(code)) {
      try {
        sessionStorage.setItem(HACKATHON_INVITE_KEY, code)
        sessionStorage.setItem('sltc-open-tab', 'hackathons')
      } catch { /* private mode: the code in the email can be typed instead */ }
    }
    return <Navigate to="/portal" replace />
  }
  // A tapped pop-up notification opens /portal?open=<tab>; the portal switches to that tab.
  const openTab = location.pathname.startsWith('/portal') ? new URLSearchParams(location.search).get('open') : null
  if (openTab) {
    if (/^[a-z]{1,20}$/.test(openTab)) {
      try { sessionStorage.setItem('sltc-open-tab', openTab) } catch { /* storage unavailable */ }
    }
    return <Navigate to="/portal" replace />
  }
  if (location.pathname === '/reset-password') return <PasswordResetPage />
  const verifyMatch = location.pathname.match(/^\/verify-certificate(?:\/([^/]*))?\/?$/)
  if (verifyMatch) {
    let certificateId = ''
    try { certificateId = decodeURIComponent(verifyMatch[1] || '') } catch { certificateId = verifyMatch[1] || '' }
    return (
      <Suspense fallback={null}>
        <VerifyCertificatePage certificateId={certificateId.trim()} />
      </Suspense>
    )
  }
  if (location.pathname.startsWith('/portal')) {
    return (
      <Suspense fallback={<main className="portal-loading"><span className="portal-loader" /><p>Opening your SLTC portal…</p></main>}>
        <PortalDashboard />
      </Suspense>
    )
  }
  return <HomePage />
}

function HomePage() {
  const [loginOpen, setLoginOpen] = useState(false)
  const [activeActivity, setActiveActivity] = useState(null)
  const reduceMotion = useReducedMotion()
  const location = useLocation()
  const navigate = useNavigate()
  const shellRef = useRef(null)
  const aboutRef = useRef(null)
  const aboutProgress = useMotionValue(0)

  useEffect(() => {
    if (reduceMotion || !shellRef.current) return

    const ctx = gsap.context(() => {
      gsap.utils.toArray('.gsap-parallax-glow').forEach((el, idx) => {
        gsap.to(el, {
          yPercent: idx % 2 === 0 ? -16 : 16,
          ease: 'none',
          scrollTrigger: {
            trigger: el.closest('section') || el,
            start: 'top bottom',
            end: 'bottom top',
            scrub: true,
          },
        })
      })

      gsap.utils.toArray('.section-divider-line').forEach((line) => {
        gsap.fromTo(
          line,
          { scaleX: 0.2, opacity: 0.25 },
          {
            scaleX: 1,
            opacity: 1,
            duration: 1.0,
            ease: 'power3.out',
            scrollTrigger: {
              trigger: line,
              start: 'top 90%',
              once: true,
            },
          }
        )
      })

      if (aboutRef.current) {
        ScrollTrigger.create({
          trigger: aboutRef.current,
          start: 'top bottom',
          end: 'bottom top',
          onUpdate: (trigger) => aboutProgress.set(trigger.progress),
        })
      }
    }, shellRef)

    return () => ctx.revert()
  }, [reduceMotion, aboutProgress])

  useEffect(() => {
    if (!location.state?.requireLogin) return
    setLoginOpen(true)
    navigate('/', { replace: true, state: null })
  }, [location.state, navigate])

  return (
    <>
      <div className="site-shell" ref={shellRef}>
        {/* Minimal Light Glass Header: SLTC Left, Login Right */}
        <header className="topbar">
          <a className="brand" href="#top" aria-label="SLTC home">
            <div className="brand-emblem-wrap">
              <img src="/assets/sltc-symbol.png" alt="SLTC emblem" className="brand-emblem-img" />
              <span className="brand-sheen" aria-hidden="true" />
            </div>
            <span>
              <b>SLTC</b>
              <small>STUDENT-LED TECH COMMUNITY</small>
            </span>
          </a>

          <button className="button login-button" onClick={() => setLoginOpen(true)}>
            <LockKeyhole size={15} />
            <span>Login</span>
          </button>
        </header>

        <main>
          {/* COLLEGE & DEPARTMENT INTRODUCTION */}
          <CollegeIntro guide={<GitaChat variant="inline" onLogin={() => setLoginOpen(true)} />} />

          {/* HERO SECTION */}
          <section className="hero" id="home">
            <div className="hero-ambient-grid" aria-hidden="true" />
            <CircuitBackdrop variant="hero" />
            <div className="hero-glow glow-one gsap-parallax-glow" aria-hidden="true" />
            <div className="hero-glow glow-two gsap-parallax-glow" aria-hidden="true" />

            <motion.div
              className="hero-copy"
              initial={reduceMotion ? false : { opacity: 0, x: -24, rotateY: -9, rotateX: 2, z: -24 }}
              whileInView={{ opacity: 1, x: 0, rotateY: 0, rotateX: 0, z: 0 }}
              viewport={{ once: true, amount: 0.3 }}
              transition={{ duration: 1.05, delay: 0.06, ease: [0.16, 1, 0.3, 1] }}
              style={reduceMotion ? undefined : { transformStyle: 'preserve-3d', transformOrigin: 'left center' }}
            >
              <motion.div
                className="hero-kicker"
                initial={reduceMotion ? false : { opacity: 0, y: 12 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.65, delay: 0.1 }}
              >
                <span className="kicker-line" />
                <span>STUDENT-LED TECH COMMUNITY</span>
              </motion.div>

              <motion.h1
                initial={reduceMotion ? false : { opacity: 0, y: 26 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.85, delay: 0.22, ease: [0.16, 1, 0.3, 1] }}
              >
                Ideas into <span>Impact.</span>
                <br />
                Students into <span>Builders.</span>
              </motion.h1>

              <motion.p
                className="hero-description"
                initial={reduceMotion ? false : { opacity: 0, y: 14 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.72, delay: 0.5 }}
              >
                A student-powered technical community where curiosity becomes capability, collaboration creates real projects, and learning moves beyond the classroom.
              </motion.p>

              <motion.div
                className="hero-actions"
                initial={reduceMotion ? false : { opacity: 0, y: 14 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.72, delay: 0.7 }}
              >
                <a className="button button-primary" href="#activities">
                  Explore What We Do <ArrowUpRight size={17} />
                </a>
                <a className="text-link" href="#about">
                  Discover SLTC <ArrowDown size={15} />
                </a>
              </motion.div>

              <motion.div
                className="hero-proof"
                initial={reduceMotion ? false : { opacity: 0 }}
                whileInView={{ opacity: 1 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.75, delay: 0.92 }}
              >
                <span className="proof-dot" />
                <span>BY STUDENTS</span>
                <i />
                <span>FOR STUDENTS</span>
                <i />
                <span>TOGETHER WE GROW</span>
              </motion.div>
            </motion.div>

            <div className="hero-art">
              <LazyScene className="scene3d hero-scene3d">
                <HeroScene3D reducedMotion={Boolean(reduceMotion)} />
              </LazyScene>
              <HeroPlanets />

              <HeroLogoStage />
            </div>
          </section>

          <div className="section-divider-line" aria-hidden="true" />

          {/* ABOUT US SECTION */}
          <section className="about section-pad" id="about" ref={aboutRef}>
            <div className="section-glow about-glow gsap-parallax-glow" aria-hidden="true" />
            <div className="about-layout">
              <div className="about-visual-col">
                <Reveal className="about-3d-frame">
                  <LazyScene className="scene3d about-scene3d">
                    <AboutScene3D reducedMotion={Boolean(reduceMotion)} scrollProgress={aboutProgress} />
                  </LazyScene>
                  <div className="about-frame-caption">
                    <Sparkles size={14} />
                    <span>LEARN · COLLABORATE · INNOVATE</span>
                  </div>
                </Reveal>
              </div>

              <div className="about-content-col">
                <Reveal>
                  <div className="section-heading">
                    <span className="eyebrow">ABOUT US</span>
                    <h2>
                      Where practical skills
                      <br />
                      <em>take shape together.</em>
                    </h2>
                  </div>
                </Reveal>

                <Reveal delay={0.1} className="about-lead">
                  <p className="about-lead-primary">
                    SLTC is a student-led technical community focused on practical learning, collaboration, innovation and building real-world skills.
                  </p>
                  <p>
                    Through peer-driven workshops, focused engineering sprints, and open collaboration, students turn theoretical foundations into real capability.
                  </p>
                </Reveal>

                <div className="about-pillars">
                  <Reveal delay={0.14} className="about-pillar">
                    <div className="about-pillar-head" aria-hidden="true">
                      <span className="about-pillar-index">01</span>
                      <span className="about-pillar-icon"><Lightbulb size={26} /></span>
                      <span className="about-pillar-rule" />
                    </div>
                    <div className="about-pillar-body">
                      <h3>Practical Learning</h3>
                      <p>Build lasting confidence through hands-on coding, labs, and applied experimentation.</p>
                    </div>
                  </Reveal>

                  <Reveal delay={0.22} className="about-pillar">
                    <div className="about-pillar-head" aria-hidden="true">
                      <span className="about-pillar-index">02</span>
                      <span className="about-pillar-icon"><UsersRound size={26} /></span>
                      <span className="about-pillar-rule" />
                    </div>
                    <div className="about-pillar-body">
                      <h3>Collaborative Growth</h3>
                      <p>Learn alongside dedicated peers and mentors who share knowledge generously.</p>
                    </div>
                  </Reveal>
                </div>
              </div>
            </div>
          </section>

          <div className="section-divider-line" aria-hidden="true" />

          {/* OUR MAIN ACTIVITIES SECTION */}
          <section className="activities section-pad" id="activities">
            <LazyScene className="scene3d activities-scene3d">
              <ActivitiesScene3D activeIndex={activeActivity} reducedMotion={Boolean(reduceMotion)} />
            </LazyScene>

            <div className="activities-inner">
              <div className="activities-top">
                <Reveal>
                  <span className="eyebrow">OUR MAIN ACTIVITIES</span>
                  <h2>
                    Four pillars that turn
                    <br />
                    <em>curiosity into craft.</em>
                  </h2>
                </Reveal>
                <Reveal delay={0.1}>
                  <p>
                    Focused pathways designed to take students from foundational concepts to collaborative engineering and bold innovation.
                  </p>
                </Reveal>
              </div>

              <div className="activity-grid">
                {activities.map((activity, index) => (
                  <ActivityCard3D
                    key={activity.id}
                    activity={activity}
                    index={index}
                    isActive={activeActivity === index}
                    onActivate={setActiveActivity}
                  />
                ))}
              </div>
            </div>
          </section>

          <div className="section-divider-line" aria-hidden="true" />

          {/* VISION & MISSION SECTION */}
          <section className="purpose section-pad" id="purpose">
            <div className="purpose-inner">
              <Reveal>
                <div className="purpose-intro">
                  <span className="eyebrow">VISION &amp; MISSION</span>
                  <h2>
                    Rooted in purpose.
                    <br />
                    <em>Driven by possibility.</em>
                  </h2>
                </div>
              </Reveal>

              <div className="purpose-stage">
                <TiltGlassCard delay={0.08} maxTilt={6} className="purpose-card vision">
                  <div className="purpose-symbol">
                    <Compass size={24} />
                  </div>
                  <span className="eyebrow">{visionMission.vision.label}</span>
                  <h3>{visionMission.vision.title}</h3>
                  <p>{visionMission.vision.text}</p>
                </TiltGlassCard>

                <div className="purpose-centerpiece" aria-hidden="true">
                  <LazyScene className="scene3d purpose-scene3d">
                    <PurposeScene3D reducedMotion={Boolean(reduceMotion)} />
                  </LazyScene>
                </div>

                <TiltGlassCard delay={0.16} maxTilt={6} className="purpose-card mission">
                  <div className="purpose-symbol">
                    <Target size={24} />
                  </div>
                  <span className="eyebrow">{visionMission.mission.label}</span>
                  <h3>{visionMission.mission.title}</h3>
                  <p>{visionMission.mission.text}</p>
                </TiltGlassCard>
              </div>
            </div>
          </section>

          <div className="section-divider-line" aria-hidden="true" />

          {/* OUR TEAM SECTION */}
          <section className="team section-pad" id="team">
            <div className="section-glow team-glow gsap-parallax-glow" aria-hidden="true" />
            <div className="team-inner">
              <Reveal>
                <div className="team-heading">
                  <div>
                    <span className="eyebrow">OUR TEAM</span>
                    <h2>
                      A community built
                      <br />
                      <em>by students.</em>
                    </h2>
                  </div>
                  <p>
                    Meet the student leaders guiding technical learning, design, outreach, and collaborative sessions across SLTC.
                  </p>
                </div>
              </Reveal>

              <Reveal>
                <TeamSection members={teamMembers} />
              </Reveal>
            </div>
          </section>
        </main>

        {/* REDESIGNED CLEAN WARM-IVORY FOOTER */}
        <footer className="footer-section" id="footer">
          <CircuitBackdrop variant="footer" />
          <LazyScene className="scene3d footer-scene3d">
            <ClosingScene3D reducedMotion={Boolean(reduceMotion)} />
          </LazyScene>

          <div className="footer-inner">
            <div className="footer-top">
              <div className="footer-brand-block">
                <ClosingLogoStage />
                <div className="footer-identity">
                  <strong>SLTC — Student-Led Tech Community</strong>
                  <span>Gouthami Institute of Technology and Management for Women</span>
                </div>
              </div>

              <Reveal delay={0.08} className="footer-motto-block">
                <span className="eyebrow">OUR MOTTO</span>
                <p className="footer-motto-quote">By Students. For Students. Together We Grow.</p>
                <div className="footer-actions">
                  <button className="button button-navy" onClick={() => setLoginOpen(true)}>
                    Member Login <ArrowUpRight size={15} />
                  </button>
                  <a href="#top" className="back-top-btn">
                    Back to Top <ArrowUp size={15} />
                  </a>
                </div>
              </Reveal>
            </div>
          </div>
        </footer>
      </div>

      <GitaLauncher onLogin={() => setLoginOpen(true)} hidden={loginOpen} />

      <AnimatePresence>
        {loginOpen && (
          <LoginModal
            onClose={() => setLoginOpen(false)}
            onAuthenticated={(authenticatedUser) => {
              setLoginOpen(false)
              navigate(`/portal/${authenticatedUser.role}`)
            }}
          />
        )}
      </AnimatePresence>
    </>
  )
}
