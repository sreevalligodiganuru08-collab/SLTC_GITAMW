import { Canvas, useFrame } from '@react-three/fiber'
import { useRef } from 'react'

function ActiveRingBeacon({ activeIndex, reducedMotion }) {
  const groupRef = useRef()
  const ringRef = useRef()

  useFrame((state, delta) => {
    if (!groupRef.current) return
    const targetX = activeIndex !== null ? (activeIndex - 1.5) * 2.4 : state.pointer.x * 1.8
    const targetY = activeIndex !== null ? 0.1 : state.pointer.y * 0.35
    groupRef.current.position.x += (targetX - groupRef.current.position.x) * 0.08
    groupRef.current.position.y += (targetY - groupRef.current.position.y) * 0.08

    if (!reducedMotion && ringRef.current) {
      ringRef.current.rotation.z += delta * 0.32
      ringRef.current.rotation.x = Math.sin(state.clock.elapsedTime * 0.55) * 0.2 + 1.1
    }
  })

  return (
    <group ref={groupRef}>
      <mesh ref={ringRef} rotation={[1.1, 0.2, 0]}>
        <torusGeometry args={[1.25, 0.012, 12, 84]} />
        <meshStandardMaterial
          color="#C99A35"
          metalness={0.45}
          roughness={0.25}
          transparent
          opacity={activeIndex !== null ? 0.45 : 0.16}
        />
      </mesh>
    </group>
  )
}

export default function ActivitiesScene3D({ activeIndex = null, reducedMotion = false }) {
  return (
    <Canvas
      camera={{ position: [0, 0, 6.2], fov: 44 }}
      dpr={[1, 1.35]}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
    >
      <hemisphereLight args={['#FFFFFF', '#EAF1FA', 1.35]} />
      <directionalLight position={[3, 4, 4]} intensity={1.2} color="#FFF8E7" />
      <ActiveRingBeacon activeIndex={activeIndex} reducedMotion={reducedMotion} />
    </Canvas>
  )
}
