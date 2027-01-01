import { Canvas, useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'

// Ambient layer behind the hero logo: a few soft gold and ivory specks drifting slowly around
// the disc. The orbit line and the four activity symbols are drawn in HTML (HeroPlanets), so
// they line up exactly with the logo disc at every screen size.
const SPECKS = 22

// Small deterministic hash so the specks land in the same places on every load.
const hash = (n) => {
  const x = Math.sin(n * 127.1 + 311.7) * 43758.5453
  return x - Math.floor(x)
}

function AmbientSpecks({ reducedMotion }) {
  const groupRef = useRef()
  const specks = useMemo(
    () => Array.from({ length: SPECKS }, (_, index) => {
      const angle = hash(index) * Math.PI * 2
      const distance = 1.9 + hash(index + 40) * 0.9
      return {
        position: [Math.cos(angle) * distance, Math.sin(angle) * distance, (hash(index + 80) - 0.5) * 0.6],
        size: 0.014 + hash(index + 120) * 0.02,
        gold: index % 3 !== 0,
      }
    }),
    [],
  )

  useFrame((state) => {
    if (!groupRef.current || reducedMotion) return
    // Same anticlockwise direction as the orbiting symbols, much slower.
    groupRef.current.rotation.z = state.clock.elapsedTime * 0.025
  })

  return (
    <group ref={groupRef}>
      {specks.map((speck, index) => (
        <mesh key={index} position={speck.position}>
          <sphereGeometry args={[speck.size, 10, 10]} />
          <meshBasicMaterial
            color={speck.gold ? '#C99A35' : '#F5D98E'}
            transparent
            opacity={speck.gold ? 0.45 : 0.7}
            depthWrite={false}
            toneMapped={false}
          />
        </mesh>
      ))}
    </group>
  )
}

function HeroStudioRig({ reducedMotion }) {
  const rigRef = useRef()

  useFrame((state) => {
    if (!rigRef.current || reducedMotion) return
    const targetY = state.pointer.x * 0.045
    const targetX = -state.pointer.y * 0.035
    rigRef.current.rotation.y += (targetY - rigRef.current.rotation.y) * 0.04
    rigRef.current.rotation.x += (targetX - rigRef.current.rotation.x) * 0.04
  })

  return (
    <group ref={rigRef} position={[0, 0, -0.3]}>
      <AmbientSpecks reducedMotion={reducedMotion} />
    </group>
  )
}

export default function HeroScene3D({ reducedMotion = false }) {
  return (
    <Canvas
      camera={{ position: [0, 0, 7.2], fov: 40 }}
      dpr={[1, 1.5]}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
    >
      <HeroStudioRig reducedMotion={reducedMotion} />
    </Canvas>
  )
}
