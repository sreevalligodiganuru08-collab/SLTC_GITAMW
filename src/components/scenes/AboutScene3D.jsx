import { Canvas, useFrame } from '@react-three/fiber'
import { useEffect, useMemo, useRef } from 'react'
import * as THREE from 'three'

const GOLD = '#D6AE59'
const ROYAL_BLUE = '#315F9F'

function smoothProgress(value) {
  const clamped = THREE.MathUtils.clamp(value, 0, 1)
  return clamped * clamped * (3 - 2 * clamped)
}

function createPageGeometry(side, width, depth) {
  const columns = 22
  const rows = 16
  const positions = []
  const indices = []

  for (let row = 0; row <= rows; row += 1) {
    const v = row / rows
    const z = (v - 0.5) * depth

    for (let column = 0; column <= columns; column += 1) {
      const u = column / columns
      const x = side * u * width
      const arch = Math.sin(u * Math.PI) * 0.1
      const curl = Math.pow(u, 3) * 0.1
      positions.push(x, arch + curl, z + Math.sin(u * Math.PI) * Math.sin(v * Math.PI) * 0.035)
    }
  }

  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const a = row * (columns + 1) + column
      const b = a + 1
      const c = a + columns + 1
      const d = c + 1
      indices.push(a, c, b, b, c, d)
    }
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  return geometry
}

function makeCurve(points) {
  return new THREE.CatmullRomCurve3(points.map(([x, y, z]) => new THREE.Vector3(x, y, z)))
}

const branchPaths = [
  { radius: 0.035, delay: 0.95, points: [[0, -0.5, 0], [0.02, -0.1, 0], [-0.04, 0.28, 0], [0.02, 0.62, 0], [0, 0.98, 0]] },
  { radius: 0.022, delay: 1.12, points: [[-0.02, 0.17, 0], [-0.2, 0.48, 0.01], [-0.48, 0.7, 0.02], [-0.7, 1.04, 0.04]] },
  { radius: 0.019, delay: 1.2, points: [[0.02, 0.33, 0], [0.25, 0.58, 0.02], [0.48, 0.78, 0.02], [0.68, 1.12, 0.05]] },
  { radius: 0.016, delay: 1.3, points: [[-0.22, 0.49, 0], [-0.53, 0.54, 0.06], [-0.8, 0.8, 0.08], [-0.92, 1.08, 0.1]] },
  { radius: 0.016, delay: 1.34, points: [[0.25, 0.58, 0], [0.54, 0.61, 0.04], [0.82, 0.87, 0.08], [0.91, 1.18, 0.1]] },
  { radius: 0.013, delay: 1.44, points: [[-0.48, 0.7, 0.02], [-0.42, 0.99, 0.06], [-0.57, 1.28, 0.08]] },
  { radius: 0.013, delay: 1.48, points: [[0.48, 0.78, 0.02], [0.4, 1.06, 0.06], [0.52, 1.34, 0.08]] },
]

const circuitPaths = [
  [[0.08, -0.51, -0.46], [0.3, -0.49, -0.46], [0.42, -0.46, -0.28], [0.82, -0.45, -0.28], [1.02, -0.43, -0.1]],
  [[0.08, -0.51, 0.46], [0.28, -0.49, 0.46], [0.4, -0.46, 0.26], [0.78, -0.45, 0.26], [0.96, -0.43, 0.08]],
  [[-0.08, -0.51, -0.46], [-0.3, -0.49, -0.46], [-0.42, -0.46, -0.28], [-0.82, -0.45, -0.28], [-1.02, -0.43, -0.1]],
  [[-0.08, -0.51, 0.46], [-0.28, -0.49, 0.46], [-0.4, -0.46, 0.26], [-0.78, -0.45, 0.26], [-0.96, -0.43, 0.08]],
]

function DrawnTube({
  points,
  radius,
  color,
  delay = 1.1,
  duration = 0.9,
  metalness = 0.58,
  glow = 0.22,
  pulse = false,
  reducedMotion = false,
}) {
  const meshRef = useRef()
  const materialRef = useRef()
  const startedAt = useRef(null)
  const geometry = useMemo(() => new THREE.TubeGeometry(makeCurve(points), 48, radius, 6, false), [points, radius])

  useFrame((state) => {
    if (!meshRef.current) return
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const progress = reducedMotion ? 1 : smoothProgress((elapsed - delay) / duration)
    const indexCount = geometry.index?.count ?? 0
    geometry.setDrawRange(0, Math.floor(indexCount * progress))
    if (pulse && materialRef.current) {
      materialRef.current.emissiveIntensity = reducedMotion
        ? glow
        : glow * (0.78 + Math.sin(elapsed * 1.8 + delay) * 0.18)
    }
  })

  return (
    <mesh ref={meshRef} geometry={geometry}>
      <meshStandardMaterial
        ref={materialRef}
        color={color}
        metalness={metalness}
        roughness={0.28}
        emissive={color}
        emissiveIntensity={glow}
      />
    </mesh>
  )
}

function CanopyLeaves({ reducedMotion }) {
  const canopyRef = useRef()
  const leavesRef = useRef()
  const startedAt = useRef(null)
  const leafGeometry = useMemo(() => {
    const shape = new THREE.Shape()
    shape.moveTo(0, 0)
    shape.bezierCurveTo(0.12, 0.12, 0.32, 0.14, 0.46, 0)
    shape.bezierCurveTo(0.32, -0.14, 0.12, -0.12, 0, 0)
    return new THREE.ExtrudeGeometry(shape, {
      depth: 0.012,
      bevelEnabled: true,
      bevelThickness: 0.003,
      bevelSize: 0.005,
      bevelSegments: 2,
      curveSegments: 10,
    })
  }, [])

  const placements = useMemo(() => {
    const clusters = [
      [-0.75, 1.1, 0.04],
      [-0.43, 1.32, 0.12],
      [0, 1.43, 0.03],
      [0.43, 1.32, 0.1],
      [0.75, 1.1, 0.04],
    ]
    const transforms = []
    clusters.forEach(([cx, cy, cz], clusterIndex) => {
      for (let index = 0; index < 5; index += 1) {
        const angle = (index / 5) * Math.PI * 2 + clusterIndex * 0.32
        const radius = 0.08 + ((index + clusterIndex) % 3) * 0.025
        transforms.push({
            position: [cx + Math.cos(angle) * radius, cy - 1.12 + Math.sin(angle) * radius, cz + ((index % 2) * 0.035)],
          rotation: angle + (clusterIndex % 2 ? Math.PI : 0),
          scale: 0.62 + ((index + clusterIndex) % 3) * 0.09,
          color: (index + clusterIndex) % 4 === 0 ? ROYAL_BLUE : GOLD,
        })
      }
    })
    return transforms
  }, [])

  useEffect(() => {
    const mesh = leavesRef.current
    if (!mesh) return
    const dummy = new THREE.Object3D()
    const colors = { [GOLD]: new THREE.Color(GOLD), [ROYAL_BLUE]: new THREE.Color(ROYAL_BLUE) }

    placements.forEach((leaf, index) => {
      dummy.position.set(...leaf.position)
      dummy.rotation.set(((index % 3) - 1) * 0.18, ((index % 4) - 1.5) * 0.12, leaf.rotation)
      dummy.scale.set(leaf.scale, leaf.scale, leaf.scale)
      dummy.updateMatrix()
      mesh.setMatrixAt(index, dummy.matrix)
      mesh.setColorAt(index, colors[leaf.color])
    })

    mesh.instanceMatrix.needsUpdate = true
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true
  }, [placements])

  useFrame((state) => {
    if (!canopyRef.current) return
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const growth = reducedMotion ? 1 : smoothProgress((elapsed - 1.15) / 1.25)
    const pointerX = reducedMotion ? 0 : state.pointer.x
    const pointerY = reducedMotion ? 0 : state.pointer.y
    canopyRef.current.scale.setScalar(growth)
    canopyRef.current.position.y = 1.12 * growth
    canopyRef.current.rotation.z = reducedMotion
      ? 0
      : Math.sin(elapsed * 0.68) * 0.028 + pointerX * 0.025
    canopyRef.current.rotation.x = reducedMotion ? 0 : -pointerY * 0.035
  })

  return (
    <group ref={canopyRef}>
      <instancedMesh ref={leavesRef} args={[leafGeometry, undefined, placements.length]} frustumCulled={false}>
        <meshStandardMaterial
          color="#FFFFFF"
          side={THREE.DoubleSide}
          roughness={0.34}
          metalness={0.12}
          emissive="#513D16"
          emissiveIntensity={0.16}
        />
      </instancedMesh>
    </group>
  )
}

function TreeFireflies({ reducedMotion }) {
  const meshRef = useRef()
  const startedAt = useRef(null)
  const dummy = useMemo(() => new THREE.Object3D(), [])
  const position = useMemo(() => new THREE.Vector3(), [])
  const curves = useMemo(() => branchPaths.map(({ points }) => makeCurve(points)), [])
  const motes = useMemo(
    () => [
      { branch: 0, speed: 0.09, offset: 0.16 },
      { branch: 1, speed: 0.12, offset: 0.54 },
      { branch: 2, speed: 0.1, offset: 0.8 },
      { branch: 3, speed: 0.14, offset: 0.34 },
      { branch: 4, speed: 0.11, offset: 0.66 },
      { branch: 5, speed: 0.13, offset: 0.48 },
      { branch: 6, speed: 0.1, offset: 0.9 },
    ],
    []
  )

  useFrame((state) => {
    const mesh = meshRef.current
    if (!mesh) return
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const reveal = reducedMotion ? 1 : smoothProgress((elapsed - 2.05) / 0.85)

    motes.forEach((mote, index) => {
      const progress = reducedMotion ? mote.offset : (elapsed * mote.speed + mote.offset) % 1
      curves[mote.branch].getPointAt(progress, position)
      dummy.position.copy(position)
      dummy.position.z += 0.035
      const shimmer = reducedMotion ? 0.8 : 0.62 + (Math.sin(elapsed * 2.2 + index) + 1) * 0.2
      dummy.scale.setScalar(shimmer * reveal)
      dummy.updateMatrix()
      mesh.setMatrixAt(index, dummy.matrix)
    })

    mesh.instanceMatrix.needsUpdate = true
  })

  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, motes.length]} frustumCulled={false}>
      <sphereGeometry args={[0.026, 12, 12]} />
      <meshStandardMaterial
        color="#FFF4D5"
        emissive={GOLD}
        emissiveIntensity={1.6}
        roughness={0.26}
        toneMapped={false}
      />
    </instancedMesh>
  )
}

function Book({ reducedMotion }) {
  const leftCover = useRef()
  const rightCover = useRef()
  const leftPages = useRef()
  const rightPages = useRef()
  const startedAt = useRef(null)
  const leftPage = useMemo(() => createPageGeometry(-1, 1.28, 1.34), [])
  const rightPage = useMemo(() => createPageGeometry(1, 1.28, 1.34), [])

  useFrame((state) => {
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const open = reducedMotion ? 1 : smoothProgress((elapsed - 0.12) / 1.12)
    if (leftCover.current) leftCover.current.rotation.z = -0.92 * (1 - open)
    if (rightCover.current) rightCover.current.rotation.z = 0.92 * (1 - open)
    if (leftPages.current) leftPages.current.scale.x = Math.max(0.001, open)
    if (rightPages.current) rightPages.current.scale.x = Math.max(0.001, open)
  })

  return (
    <group>
      <mesh position={[0, -0.75, 0]} castShadow receiveShadow>
        <boxGeometry args={[2.78, 0.19, 1.48]} />
        <meshStandardMaterial color="#173B70" metalness={0.28} roughness={0.38} />
      </mesh>

      <mesh position={[0, -0.63, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <cylinderGeometry args={[0.075, 0.075, 1.46, 20]} />
        <meshStandardMaterial color={GOLD} metalness={0.72} roughness={0.24} />
      </mesh>

      {[-1, 1].map((side) => (
        <group key={side} ref={side < 0 ? leftPages : rightPages} position={[0, -0.57, 0]}>
          <mesh geometry={side < 0 ? leftPage : rightPage} receiveShadow>
            <meshPhysicalMaterial
              color={side < 0 ? '#FFFDF7' : '#FFFFFF'}
              roughness={0.52}
              clearcoat={0.12}
              clearcoatRoughness={0.6}
              side={THREE.DoubleSide}
            />
          </mesh>
          <mesh position={[side * 0.66, -0.018, 0]}>
            <boxGeometry args={[1.22, 0.025, 1.38]} />
            <meshStandardMaterial color="#F1E9D7" roughness={0.76} />
          </mesh>
        </group>
      ))}

      <group ref={leftCover} position={[-0.03, -0.66, 0]}>
        <mesh position={[-0.65, -0.005, 0]} castShadow>
          <boxGeometry args={[1.3, 0.075, 1.48]} />
          <meshStandardMaterial color="#102A52" metalness={0.34} roughness={0.34} />
        </mesh>
        <mesh position={[-0.65, 0.036, 0]}>
          <boxGeometry args={[1.24, 0.012, 1.42]} />
          <meshStandardMaterial color={GOLD} metalness={0.66} roughness={0.29} />
        </mesh>
      </group>
      <group ref={rightCover} position={[0.03, -0.66, 0]}>
        <mesh position={[0.65, -0.005, 0]} castShadow>
          <boxGeometry args={[1.3, 0.075, 1.48]} />
          <meshStandardMaterial color="#102A52" metalness={0.34} roughness={0.34} />
        </mesh>
        <mesh position={[0.65, 0.036, 0]}>
          <boxGeometry args={[1.24, 0.012, 1.42]} />
          <meshStandardMaterial color={GOLD} metalness={0.66} roughness={0.29} />
        </mesh>
      </group>
    </group>
  )
}

function InnovationTree({ reducedMotion }) {
  const treeRef = useRef()
  const startedAt = useRef(null)

  useFrame((state) => {
    if (!treeRef.current) return
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const growth = reducedMotion ? 1 : smoothProgress((elapsed - 0.78) / 1.75)
    const pointerX = reducedMotion ? 0 : state.pointer.x
    treeRef.current.scale.y = growth
    treeRef.current.scale.x = 0.84 + growth * 0.16
    treeRef.current.position.y = -0.5 * (1 - growth)
    treeRef.current.rotation.z = reducedMotion
      ? 0
      : Math.sin(elapsed * 0.58) * 0.012 + pointerX * 0.025
  })

  return (
    <group ref={treeRef}>
      {branchPaths.map((branch, index) => (
        <DrawnTube
          key={index}
          points={branch.points}
          radius={branch.radius}
          color={index === 0 || index % 2 === 0 ? GOLD : ROYAL_BLUE}
          delay={branch.delay}
          duration={0.72}
          glow={index === 0 || index % 2 === 0 ? 0.62 : 0.35}
          pulse
          reducedMotion={reducedMotion}
        />
      ))}
      <CanopyLeaves reducedMotion={reducedMotion} />
      <TreeFireflies reducedMotion={reducedMotion} />
      <mesh position={[0.02, 0.94, 0.01]}>
        <sphereGeometry args={[0.046, 16, 16]} />
        <meshStandardMaterial color="#FFF4CC" emissive={GOLD} emissiveIntensity={1.4} />
      </mesh>
    </group>
  )
}

function CircuitNetwork({ reducedMotion }) {
  const nodeRefs = useRef([])
  const startedAt = useRef(null)

  useFrame((state) => {
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const reveal = reducedMotion ? 1 : smoothProgress((elapsed - 0.72) / 1.35)
    nodeRefs.current.forEach((node, index) => {
      if (!node) return
      node.scale.setScalar(reveal)
      node.material.emissiveIntensity = reducedMotion
        ? 0.55
        : 0.25 + 0.55 * (0.5 + Math.sin(elapsed * 1.8 + index) * 0.5)
    })
  })

  return (
    <group>
      {circuitPaths.map((path, index) => (
        <DrawnTube
          key={index}
          points={path}
          radius={index % 2 === 0 ? 0.016 : 0.011}
          color={index % 2 === 0 ? GOLD : ROYAL_BLUE}
          delay={0.85 + index * 0.1}
          duration={0.82}
          glow={index % 2 === 0 ? 0.8 : 0.32}
          reducedMotion={reducedMotion}
        />
      ))}
      {[
        [-1.02, -0.43, -0.1],
        [-0.96, -0.43, 0.08],
        [1.02, -0.43, -0.1],
        [0.96, -0.43, 0.08],
      ].map((position, index) => (
        <mesh
          key={index}
          ref={(node) => {
            nodeRefs.current[index] = node
          }}
          position={position}
        >
          <sphereGeometry args={[0.035, 16, 16]} />
          <meshStandardMaterial
            color={index % 2 === 0 ? '#FFF0C0' : '#C9DCFF'}
            emissive={index % 2 === 0 ? GOLD : ROYAL_BLUE}
            emissiveIntensity={0.5}
            metalness={0.34}
            roughness={0.3}
          />
        </mesh>
      ))}
    </group>
  )
}

function LearningSculpture({ reducedMotion, scrollProgress }) {
  const groupRef = useRef()
  const startedAt = useRef(null)

  useFrame((state) => {
    if (!groupRef.current) return
    if (startedAt.current === null) startedAt.current = state.clock.elapsedTime
    const elapsed = state.clock.elapsedTime - startedAt.current
    const scroll = scrollProgress?.get?.() ?? 0
    const pointerX = reducedMotion ? 0 : state.pointer.x
    const pointerY = reducedMotion ? 0 : state.pointer.y
    const targetY = reducedMotion ? 0 : pointerX * 0.12 + (scroll - 0.5) * 0.08
    const targetX = -pointerY * 0.07

    groupRef.current.rotation.y += (targetY - groupRef.current.rotation.y) * 0.045
    groupRef.current.rotation.x += (targetX - groupRef.current.rotation.x) * 0.045
    groupRef.current.position.y = reducedMotion ? 0 : Math.sin(elapsed * 0.68) * 0.025
  })

  return (
    <group ref={groupRef} position={[0, 0.02, 0]}>
      <Book reducedMotion={reducedMotion} />
      <CircuitNetwork reducedMotion={reducedMotion} />
      <InnovationTree reducedMotion={reducedMotion} />
    </group>
  )
}

function AboutStudio({ reducedMotion, scrollProgress }) {
  return (
    <>
      <hemisphereLight args={['#FFFFFF', '#AFC7E7', 1.35]} />
      <ambientLight intensity={0.4} />
      <directionalLight position={[-3, 5, 4]} intensity={2.2} color="#FFF4D8" />
      <directionalLight position={[4, 2, -3]} intensity={1.2} color="#8DB7FF" />
      <pointLight position={[0, 1.8, 1.1]} intensity={1.5} color="#EAC66D" distance={4.5} />
      <LearningSculpture reducedMotion={reducedMotion} scrollProgress={scrollProgress} />
    </>
  )
}

export default function AboutScene3D({ reducedMotion = false, scrollProgress }) {
  return (
    <Canvas
      camera={{ position: [0, 2.2, 6], fov: 39 }}
      dpr={[1, 1.3]}
      gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}
    >
      <AboutStudio reducedMotion={reducedMotion} scrollProgress={scrollProgress} />
    </Canvas>
  )
}
