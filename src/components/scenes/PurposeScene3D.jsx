import { Canvas, useFrame } from '@react-three/fiber'
import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'

const routePoints = [
  [
    [-1, -0.36, 0],
    [-0.74, -0.25, 0.18],
    [-0.44, 0.06, 0.24],
    [-0.12, 0.27, 0.14],
    [0.14, 0.12, -0.08],
    [0.48, -0.2, -0.2],
    [0.76, -0.12, -0.12],
    [1, 0.28, 0],
  ],
  [
    [-1, 0.28, -0.08],
    [-0.76, 0.1, -0.2],
    [-0.44, -0.2, -0.18],
    [-0.1, -0.28, 0.04],
    [0.15, -0.04, 0.24],
    [0.46, 0.24, 0.18],
    [0.76, 0.16, 0.08],
    [1, -0.32, 0],
  ],
]

function createRoute(points) {
  return new THREE.CatmullRomCurve3(
    points.map(([x, y, z]) => new THREE.Vector3(x, y, z)),
    false,
    'centripetal'
  )
}

function PurposePrism({ reducedMotion, vertical }) {
  const rigRef = useRef()
  const prismRef = useRef()
  const trackRefs = useRef([])
  const highlightRefs = useRef([])
  const pulseRefs = useRef([])
  const startedAt = useRef(null)

  const { routes, trackGeometries, highlightGeometries, endpoints, prismEdges } = useMemo(() => {
    const curves = routePoints.map(createRoute)
    const facetedGeometry = new THREE.OctahedronGeometry(0.48, 0)
    const edges = new THREE.EdgesGeometry(facetedGeometry)
    facetedGeometry.dispose()

    return {
      routes: curves,
      trackGeometries: curves.map((curve, index) => new THREE.TubeGeometry(curve, 96, index === 0 ? 0.055 : 0.042, 10, false)),
      highlightGeometries: curves.map((curve) => {
        const points = curve.points.map((point) => new THREE.Vector3(point.x, point.y, point.z + 0.055))
        return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, false, 'centripetal'), 96, 0.009, 6, false)
      }),
      endpoints: curves.flatMap((curve) => [curve.getPointAt(0), curve.getPointAt(1)]),
      prismEdges: edges,
    }
  }, [])

  useFrame((state, delta) => {
    const time = state.clock.elapsedTime
    const pointer = state.pointer
    if (startedAt.current === null) startedAt.current = time
    const elapsed = time - startedAt.current

    trackRefs.current.forEach((mesh, index) => {
      if (!mesh) return
      const progress = reducedMotion ? 1 : THREE.MathUtils.smoothstep(elapsed - index * 0.22, 0, 1.25)
      mesh.geometry.setDrawRange(0, Math.floor((mesh.geometry.index?.count ?? 0) * progress))
    })
    highlightRefs.current.forEach((mesh, index) => {
      if (!mesh) return
      const progress = reducedMotion ? 1 : THREE.MathUtils.smoothstep(elapsed - index * 0.22, 0, 1.25)
      mesh.geometry.setDrawRange(0, Math.floor((mesh.geometry.index?.count ?? 0) * progress))
    })

    if (rigRef.current) {
      const targetX = reducedMotion ? 0 : pointer.y * 0.08
      const targetY = reducedMotion ? 0 : Math.sin(time * 0.38) * 0.12 + pointer.x * 0.12
      rigRef.current.rotation.x = THREE.MathUtils.damp(rigRef.current.rotation.x, targetX, 3.2, delta)
      rigRef.current.rotation.y = THREE.MathUtils.damp(rigRef.current.rotation.y, targetY, 3.2, delta)
      rigRef.current.position.y = reducedMotion ? 0 : Math.sin(time * 0.7) * 0.035
    }

    if (prismRef.current && !reducedMotion) {
      prismRef.current.rotation.x = time * 0.24
      prismRef.current.rotation.y = -time * 0.38
      prismRef.current.scale.setScalar(1 + Math.sin(time * 1.6) * 0.055)
    }

    pulseRefs.current.forEach((pulse, index) => {
      if (!pulse) return
      const routeIndex = index % routes.length
      const progress = reducedMotion ? 0.5 : (time * 0.15 + index * 0.27) % 1
      pulse.position.copy(routes[routeIndex].getPointAt(progress))
      pulse.position.z += 0.075
    })
  })

  return (
    <group rotation={[0, 0, vertical ? Math.PI / 2 : 0]}>
      <group ref={rigRef}>
        {trackGeometries.map((geometry, index) => (
          <mesh
            key={`route-${index}`}
            ref={(node) => {
              trackRefs.current[index] = node
            }}
            geometry={geometry}
          >
            <meshStandardMaterial
              color={index === 0 ? '#C99A35' : '#17365F'}
              metalness={0.7}
              roughness={0.24}
              emissive={index === 0 ? '#A87519' : '#102A52'}
              emissiveIntensity={0.28}
            />
          </mesh>
        ))}

        {highlightGeometries.map((geometry, index) => (
          <mesh
            key={`highlight-${index}`}
            ref={(node) => {
              highlightRefs.current[index] = node
            }}
            geometry={geometry}
          >
            <meshBasicMaterial color={index === 0 ? '#FFF0C5' : '#B9D4F5'} toneMapped={false} />
          </mesh>
        ))}

        {endpoints.map((point, index) => (
          <mesh key={`anchor-${index}`} position={point}>
            <sphereGeometry args={[0.075, 18, 18]} />
            <meshStandardMaterial
              color={index % 2 === 0 ? '#17365F' : '#F3D78E'}
              metalness={0.62}
              roughness={0.22}
              emissive={index % 2 === 0 ? '#315F9F' : '#C99A35'}
              emissiveIntensity={0.24}
            />
          </mesh>
        ))}

        <mesh ref={prismRef} position={[0, 0, 0.08]}>
          <octahedronGeometry args={[0.48, 0]} />
          <meshPhysicalMaterial
            color="#FFF4D1"
            metalness={0.4}
            roughness={0.16}
            clearcoat={0.9}
            clearcoatRoughness={0.12}
            emissive="#C99A35"
            emissiveIntensity={0.28}
          />
        </mesh>
        <lineSegments geometry={prismEdges} position={[0, 0, 0.08]}>
          <lineBasicMaterial color="#FFF0C5" transparent opacity={0.86} toneMapped={false} />
        </lineSegments>
        <mesh position={[0, 0, 0.28]}>
          <icosahedronGeometry args={[0.13, 1]} />
          <meshBasicMaterial color="#FFFFFF" toneMapped={false} />
        </mesh>

        {[0, 1, 2, 3].map((index) => (
          <mesh
            key={`pulse-${index}`}
            ref={(node) => {
              pulseRefs.current[index] = node
            }}
          >
            <sphereGeometry args={[0.045, 14, 14]} />
            <meshBasicMaterial color={index % 2 === 0 ? '#FFF0C5' : '#C6DFFF'} toneMapped={false} />
          </mesh>
        ))}
      </group>
    </group>
  )
}

export default function PurposeScene3D({ reducedMotion = false }) {
  const [vertical, setVertical] = useState(false)

  useEffect(() => {
    const layout = window.matchMedia('(max-width: 900px)')
    const updateLayout = (event) => setVertical(event.matches)
    updateLayout(layout)

    if (layout.addEventListener) {
      layout.addEventListener('change', updateLayout)
      return () => layout.removeEventListener('change', updateLayout)
    }

    layout.addListener(updateLayout)
    return () => layout.removeListener(updateLayout)
  }, [])

  return (
    <Canvas
      camera={{ position: [0, 0, 4.4], fov: 36 }}
      dpr={[1, 1.35]}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
    >
      <hemisphereLight args={['#FFFFFF', '#DCE6F2', 1.3]} />
      <directionalLight position={[2, 3, 4]} intensity={1.8} color="#FFF8E7" />
      <pointLight position={[-0.8, 0.8, 1.5]} intensity={0.8} color="#EAC66D" />
      <PurposePrism reducedMotion={reducedMotion} vertical={vertical} />
    </Canvas>
  )
}
