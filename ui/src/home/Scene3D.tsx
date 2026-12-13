import { Component, Suspense, useMemo, useRef, useState, type ReactNode } from "react"
import { Canvas, useFrame, type ThreeEvent } from "@react-three/fiber"
import { ContactShadows, Html, OrbitControls, useGLTF } from "@react-three/drei"
import * as THREE from "three"
import { useInView } from "./hooks"

const MODEL = { router: "./models/router.glb", tv: "./models/tv.glb", pc: "./models/gaming-pc.glb" } as const
type ModelKey = keyof typeof MODEL

export interface Placement {
  id: string
  model: ModelKey
  position: [number, number, number]
  rotationY?: number
  size: number
  label: string
  color: string
  info: string
}

/** Loads a GLB, centres it on the floor and scales its largest side to `size`. */
function Model({ p, selected, onSelect }: { p: Placement; selected: boolean; onSelect: (id: string) => void }) {
  const { scene } = useGLTF(MODEL[p.model])
  const object = useMemo(() => {
    const clone = scene.clone(true)
    const box = new THREE.Box3().setFromObject(clone)
    const size = box.getSize(new THREE.Vector3())
    const centre = box.getCenter(new THREE.Vector3())
    const scale = p.size / Math.max(size.x, size.y, size.z)
    clone.position.set(-centre.x, -box.min.y, -centre.z)
    const group = new THREE.Group()
    group.add(clone)
    group.scale.setScalar(scale)
    return group
  }, [scene, p.size])
  const [hover, setHover] = useState(false)
  const ring = useRef<THREE.Mesh>(null)
  useFrame(({ clock }) => {
    if (ring.current) ring.current.scale.setScalar(1 + 0.06 * Math.sin(clock.elapsedTime * 3))
  })
  return (
    <group
      position={p.position}
      rotation={[0, p.rotationY ?? 0, 0]}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        e.stopPropagation()
        onSelect(p.id)
      }}
      onPointerOver={e => {
        e.stopPropagation()
        setHover(true)
        document.body.style.cursor = "pointer"
      }}
      onPointerOut={() => {
        setHover(false)
        document.body.style.cursor = ""
      }}
    >
      <primitive object={object} />
      <mesh ref={ring} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01, 0]}>
        <ringGeometry args={[p.size * 0.55, p.size * 0.6, 64]} />
        <meshBasicMaterial color={p.color} transparent opacity={selected || hover ? 0.9 : 0.35} />
      </mesh>
      <Html position={[0, p.size * 1.05, 0]} center distanceFactor={6} zIndexRange={[10, 0]}>
        <span className={`pointer-events-none whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${selected ? "bg-white text-black" : "bg-black/70 text-white"}`}
              style={{ border: `1px solid ${p.color}` }}>
          {p.label}
        </span>
      </Html>
    </group>
  )
}

/** Animated packet stream from a device to the router (coloured by traffic class). */
function Stream({ from, to, color, speed, count = 10, size = 0.06 }: {
  from: [number, number, number]
  to: [number, number, number]
  color: string
  speed: number
  count?: number
  size?: number
}) {
  const refs = useRef<(THREE.Mesh | null)[]>([])
  const a = useMemo(() => new THREE.Vector3(...from), [from])
  const b = useMemo(() => new THREE.Vector3(...to), [to])
  useFrame(({ clock }) => {
    refs.current.forEach((m, i) => {
      if (!m) return
      const t = (clock.elapsedTime * speed + i / count) % 1
      m.position.lerpVectors(a, b, t)
      m.position.y += Math.sin(t * Math.PI) * 0.35
    })
  })
  return (
    <group>
      {Array.from({ length: count }).map((_, i) => (
        <mesh key={i} ref={el => (refs.current[i] = el)}>
          <sphereGeometry args={[size, 12, 12]} />
          <meshBasicMaterial color={color} />
        </mesh>
      ))}
    </group>
  )
}

/** Keeps the page alive if WebGL is off or a model fails to load. */
class SceneBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(e: unknown) { console.warn("3D view unavailable:", e) }
  render() {
    return this.state.failed
      ? <div className="grid h-full place-items-center px-6 text-center text-sm text-white/50">3D view unavailable in this browser. The labels on the right still explain each device.</div>
      : this.props.children
  }
}

export default function Scene3D({ placements, streams, height = 460, initialSelected, caption, camera = [0, 2.4, 6.2] }: {
  placements: Placement[]
  streams: { from: string; color: string; speed: number; size?: number }[]
  height?: number
  initialSelected?: string
  caption: string
  camera?: [number, number, number]
}) {
  const [ref, inView] = useInView<HTMLDivElement>({ once: true, rootMargin: "200px" })
  const [viewport, visible] = useInView<HTMLDivElement>({ once: false, rootMargin: "0px" })
  const [selected, setSelected] = useState(initialSelected ?? placements[0].id)
  const sel = placements.find(p => p.id === selected)!
  const router = placements.find(p => p.model === "router")
  const at = (id: string) => placements.find(p => p.id === id)!.position
  return (
    <div ref={viewport} className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
      <div ref={ref} className="relative overflow-hidden rounded-[1.25rem] border border-white/10 bg-[radial-gradient(ellipse_at_center,#0d1b22_0%,#05070a_70%)]" style={{ height }}>
        {inView && (
          <SceneBoundary>
          <Canvas frameloop={visible ? "always" : "demand"} camera={{ position: camera, fov: 42 }} dpr={[1, 1.75]} gl={{ antialias: true }}>
            <ambientLight intensity={0.55} />
            <directionalLight position={[4, 6, 3]} intensity={1.4} />
            <pointLight position={[-4, 2, -2]} intensity={18} color="#2ee6d6" />
            <Suspense fallback={null}>
              {placements.map(p => (
                <Model key={p.id} p={p} selected={p.id === selected} onSelect={setSelected} />
              ))}
              {router &&
                streams.map(s => (
                  <Stream key={s.from + s.color} from={[at(s.from)[0], 0.4, at(s.from)[2]]} to={[router.position[0], 0.4, router.position[2]]}
                          color={s.color} speed={s.speed} size={s.size} />
                ))}
              <ContactShadows frames={1} position={[0, 0, 0]} opacity={0.6} scale={14} blur={2.4} far={4} />
            </Suspense>
            <OrbitControls target={[0, 0.5, 0]} enablePan={false} minDistance={4} maxDistance={12} maxPolarAngle={Math.PI / 2.1} autoRotate={visible} autoRotateSpeed={0.35} />
          </Canvas>
          </SceneBoundary>
        )}
        <span className="ai-label">AI-generated 3D illustration · drag to rotate · click a device</span>
      </div>
      <div className="glass flex flex-col justify-between p-6">
        <div>
          <p className="kicker" style={{ color: sel.color }}>{sel.label}</p>
          <p className="mt-3 text-[15px] leading-relaxed text-white/80">{sel.info}</p>
        </div>
        <div className="mt-6 flex flex-wrap gap-2">
          {placements.map(p => (
            <button key={p.id} onClick={() => setSelected(p.id)}
                    className={`rounded-full border px-3 py-1 text-[12px] ${p.id === selected ? "bg-white text-black" : "border-white/20 text-white/70 hover:text-white"}`}>
              {p.label}
            </button>
          ))}
        </div>
        <p className="mt-4 text-[11px] text-white/40">{caption}</p>
      </div>
    </div>
  )
}

useGLTF.preload(MODEL.router)
