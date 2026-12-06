import { useEffect, useRef, useState } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Grid, OrbitControls, RoundedBox } from '@react-three/drei'
import { MathUtils, type Camera, type Group, type Scene, type WebGLRenderer } from 'three'
import './App.css'

type DebugWindow = Window & {
  scene?: Scene
  __THREE_SCENE__?: Scene
  __THREE_CAMERA__?: Camera
  __THREE_RENDERER__?: WebGLRenderer
  __renderer__?: WebGLRenderer
  __THREE_DEVTOOLS__?: EventTarget
}

function Diagnostics({ report }: { report: (fps: number) => void }) {
  const { scene, camera, gl } = useThree()
  const sample = useRef({ frames: 0, seconds: 0 })

  useEffect(() => {
    if (!import.meta.env.DEV) return
    const debug = window as DebugWindow
    const bindings = {
      scene,
      __THREE_SCENE__: scene,
      __THREE_CAMERA__: camera,
      __THREE_RENDERER__: gl,
      __renderer__: gl,
    }
    Object.assign(debug, bindings)
    for (const detail of [scene, gl]) {
      debug.__THREE_DEVTOOLS__?.dispatchEvent(new CustomEvent('observe', { detail }))
    }
    return () => {
      for (const key of Object.keys(bindings) as (keyof typeof bindings)[]) {
        if (debug[key] === bindings[key]) delete debug[key]
      }
    }
  }, [scene, camera, gl])

  useFrame((_, delta) => {
    sample.current.frames += 1
    sample.current.seconds += delta
    if (sample.current.seconds >= 0.5) {
      report(Math.round(sample.current.frames / sample.current.seconds))
      sample.current = { frames: 0, seconds: 0 }
    }
  })
  return null
}

const lanes = [
  { name: 'Ingress', color: '#5af4e0', z: 0.58, direction: 1 },
  { name: 'Egress', color: '#ffb769', z: -0.58, direction: -1 },
]

function Packets({ running }: { running: boolean }) {
  const group = useRef<Group>(null)
  const elapsed = useRef(0)
  useFrame((_, delta) => {
    if (running) elapsed.current += delta
    group.current?.children.forEach((packet, index) => {
      const lane = lanes[Math.floor(index / 3)]
      const phase = (elapsed.current * 0.36 + (index % 3) / 3) % 1
      packet.position.x = lane.direction * MathUtils.lerp(-5.2, 5.2, phase)
      packet.rotation.x = elapsed.current * 1.4 + index
      packet.rotation.y = elapsed.current * 1.8
    })
  })

  return (
    <group name="Network traffic">
      <group ref={group} name="Packet streams" userData={{ running, animation: 'Procedural frame loop' }}>
        {lanes.flatMap((lane) => Array.from({ length: 3 }, (_, index) => (
          <mesh key={lane.name + index} name={`${lane.name} packet ${index + 1}`}
            position={[0, 0.34, lane.z]} castShadow>
            <boxGeometry args={[0.27, 0.21, 0.27]} />
            <meshStandardMaterial name={`${lane.name} packet finish`} color={lane.color}
              emissive={lane.color} emissiveIntensity={0.55} metalness={0.2} roughness={0.32} />
          </mesh>
        )))}
      </group>
      {lanes.map((lane) => (
        <mesh key={lane.name} name={`${lane.name} lane`} position={[0, 0.013, lane.z]}
          rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[10.8, 0.025]} />
          <meshBasicMaterial color={lane.color} transparent opacity={0.48} />
        </mesh>
      ))}
    </group>
  )
}

function Router({ selected, toggle }: { selected: boolean; toggle: () => void }) {
  return (
    <group name="HALO router">
      <RoundedBox name="Router chassis" args={[3.1, 0.65, 1.86]} radius={0.16}
        position={[0, 0.46, 0]} castShadow receiveShadow onClick={(event) => {
          event.stopPropagation()
          toggle()
        }}>
        <meshStandardMaterial name="Router graphite" color={selected ? '#295e70' : '#263f56'}
          roughness={0.42} metalness={0.28} />
      </RoundedBox>
      <RoundedBox name="Router top panel" args={[2.87, 0.12, 1.61]} radius={0.055}
        position={[0, 0.79, 0]} castShadow receiveShadow onClick={(event) => {
          event.stopPropagation()
          toggle()
        }}>
        <meshStandardMaterial name="Router lid" color={selected ? '#437f89' : '#48657d'}
          roughness={0.54} metalness={0.18} />
      </RoundedBox>
      {[-1.01, -0.78, -0.55].map((x, index) => (
        <mesh key={x} name={`Status LED ${index + 1}`} position={[x, 0.51, 0.932]}>
          <boxGeometry args={[0.105, 0.046, 0.018]} />
          <meshStandardMaterial color={index === 2 ? '#ffb769' : '#5af4e0'}
            emissive={index === 2 ? '#ffb769' : '#5af4e0'} emissiveIntensity={1.2} />
        </mesh>
      ))}
      {[-1.15, 1.15].map((x) => (
        <mesh key={x} name={x < 0 ? 'Left antenna' : 'Right antenna'}
          position={[x, 1.35, -0.62]} rotation={[0, 0, x * -0.16]} castShadow>
          <capsuleGeometry args={[0.065, 1.02, 5, 12]} />
          <meshStandardMaterial name="Antenna finish" color="#4b6578" roughness={0.46} />
        </mesh>
      ))}
    </group>
  )
}

export default function App() {
  const [fps, setFps] = useState(0)
  const [running, setRunning] = useState(true)
  const [selected, setSelected] = useState(false)
  const toggle = () => setSelected((value) => !value)

  return (
    <main className="console">
      <header>
        <div><p className="brand">HALO<span> / </span>WALK</p><h1>Packet diagnostics</h1></div>
        <div className="fps"><i /><span data-testid="fps">{fps || '—'}</span> FPS</div>
      </header>
      <section className="viewport" aria-label="Interactive 3D router">
        <Canvas shadows="percentage" dpr={[1, 1.5]}
          camera={{ position: [7, 5.4, 8.5], fov: 42, near: 0.1, far: 80 }}
          fallback={<p className="fallback">WebGL is unavailable in this browser.</p>}>
          <color attach="background" args={['#0c1522']} />
          <fog attach="fog" args={['#0c1522', 13, 32]} />
          <ambientLight name="Ambient fill" intensity={0.72} />
          <directionalLight name="Key light" position={[-3.5, 7, 4]} intensity={2.8} castShadow
            shadow-mapSize={[2048, 2048]} shadow-camera-left={-7} shadow-camera-right={7}
            shadow-camera-top={6} shadow-camera-bottom={-6} shadow-normalBias={0.025} shadow-radius={3} />
          <mesh name="Shadow ground" rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
            <planeGeometry args={[100, 100]} />
            <meshStandardMaterial name="Ground slate" color="#172638" roughness={0.95} />
          </mesh>
          <Grid name="Ground grid" position={[0, 0.009, 0]} args={[22, 16]}
            cellSize={0.5} sectionSize={2} cellColor="#283e53" sectionColor="#415b72" fadeDistance={16} />
          <Packets running={running} />
          <Router selected={selected} toggle={toggle} />
          <OrbitControls makeDefault target={[0, 0.46, 0]} minDistance={5} maxDistance={22}
            maxPolarAngle={Math.PI * 0.48} enableDamping />
          <Diagnostics report={setFps} />
        </Canvas>
        <div className="legend"><span><i />Ingress</span><span><i />Egress</span></div>
      </section>
      <footer>
        <p>Drag to orbit · Scroll to zoom</p>
        <div className="actions">
          <button type="button" aria-pressed={selected} onClick={toggle}>
            {selected ? 'Router selected' : 'Select router'}
          </button>
          <button type="button" onClick={() => setRunning((value) => !value)}>
            {running ? 'Pause packets' : 'Resume packets'}
          </button>
        </div>
      </footer>
    </main>
  )
}
