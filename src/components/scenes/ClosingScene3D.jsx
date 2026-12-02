import { Canvas, useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import * as THREE from 'three'

function SignalTrail({ points, color, direction, reducedMotion }) {
  const pulseRef = useRef()
  const curve = useMemo(
    () => new THREE.CatmullRomCurve3(points.map(([x, y, z]) => new THREE.Vector3(x, y, z))),
    [points]
  )
  const geometry = useMemo(() => new THREE.TubeGeometry(curve, 72, 0.012, 6, false), [curve])

  useFrame((state) => {
    if (!pulseRef.current) return
    const phase = state.clock.elapsedTime * 0.07 * direction + 0.5
    const time = reducedMotion ? 0.5 : ((phase % 1) + 1) % 1
    pulseRef.current.position.copy(curve.getPointAt(time))
  })

  return (
    <>
      <mesh geometry={geometry}>
        <meshStandardMaterial color={color} metalness={0.55} roughness={0.32} transparent opacity={0.48} />
      </mesh>
      <mesh ref={pulseRef}>
        <sphereGeometry args={[0.045, 16, 16]} />
        <meshStandardMaterial color="#FFFFFF" emissive={color} emissiveIntensity={1.2} />
      </mesh>
    </>
  )
}

function ClosingSignals({ reducedMotion }) {
  return (
    <group>
      <SignalTrail
        points={[[-5, -0.5, -1.2], [-3.6, -0.22, -0.85], [-2.1, -0.48, -0.72], [0, -0.2, -1.1]]}
        color="#C99A35"
        direction={1}
        reducedMotion={reducedMotion}
      />
      <SignalTrail
        points={[[5, 0.4, -1.2], [3.7, 0.12, -0.78], [2.2, 0.4, -0.68], [0, 0.18, -1.1]]}
        color="#315F9F"
        direction={-1}
        reducedMotion={reducedMotion}
      />
    </group>
  )
}

export default function ClosingScene3D({ reducedMotion = false }) {
  return (
    <Canvas
      camera={{ position: [0, 0, 5.8], fov: 42 }}
      dpr={[1, 1.25]}
      gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}
    >
      <hemisphereLight args={['#FFFFFF', '#F8F5EC', 1.35]} />
      <directionalLight position={[3, 4, 4]} intensity={1.1} color="#FFF8E7" />
      <ClosingSignals reducedMotion={reducedMotion} />
    </Canvas>
  )
}
