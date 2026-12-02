import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import * as THREE from 'three'

function EllipticalOrbit({ radiusX, radiusY, rotation, rotationSpeed, particleSpeed, color, opacity, reducedMotion }) {
  const orbitRef = useRef()
  const particleRefs = useRef([])
  const ringGeometry = useMemo(() => new THREE.TorusGeometry(1, 0.006, 6, 240), [])

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime
    if (orbitRef.current && !reducedMotion) {
      orbitRef.current.rotation.z = elapsed * rotationSpeed
    }

    particleRefs.current.forEach((particle, index) => {
      if (!particle) return
      const angle = reducedMotion ? index * Math.PI : elapsed * particleSpeed + index * Math.PI
      particle.position.set(radiusX * Math.cos(angle), radiusY * Math.sin(angle), 0.012)
    })
  })

  return (
    <group rotation={rotation}>
      <group ref={orbitRef}>
        <mesh geometry={ringGeometry} scale={[radiusX, radiusY, 1]}>
          <meshBasicMaterial
            color={color}
            transparent
            opacity={opacity}
            depthWrite={false}
            toneMapped={false}
          />
        </mesh>
        {[0, 1].map((index) => (
          <mesh
            key={index}
            ref={(node) => {
              particleRefs.current[index] = node
            }}
          >
            <sphereGeometry args={[0.032, 12, 12]} />
            <meshBasicMaterial
              color={index === 0 ? '#F5D98E' : '#FFFFFF'}
              transparent
              opacity={0.9}
              toneMapped={false}
            />
          </mesh>
        ))}
      </group>
    </group>
  )
}

function HeroStudioRig({ reducedMotion }) {
  const rigRef = useRef()
  const size = useThree((state) => state.size)
  const aspect = size.width / Math.max(size.height, 1)
  const radiusScale = size.height < 340 ? 2.7 : size.height < 450 ? 2.56 : 2.6
  const radius = radiusScale * Math.min(1, aspect)

  useFrame((state) => {
    if (!rigRef.current || reducedMotion) return
    const targetY = state.pointer.x * 0.045
    const targetX = -state.pointer.y * 0.035
    rigRef.current.rotation.y += (targetY - rigRef.current.rotation.y) * 0.04
    rigRef.current.rotation.x += (targetX - rigRef.current.rotation.x) * 0.04
  })

  return (
    <group ref={rigRef} position={[0, 0, -0.3]}>
      <EllipticalOrbit
        radiusX={radius}
        radiusY={radius}
        rotation={[0.28, 0, 0]}
        rotationSpeed={0.035}
        particleSpeed={0.22}
        color="#C99A35"
        opacity={0.5}
        reducedMotion={reducedMotion}
      />
      <EllipticalOrbit
        radiusX={radius}
        radiusY={radius}
        rotation={[-0.28, 0, Math.PI / 2]}
        rotationSpeed={-0.027}
        particleSpeed={-0.17}
        color="#18365D"
        opacity={0.36}
        reducedMotion={reducedMotion}
      />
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
