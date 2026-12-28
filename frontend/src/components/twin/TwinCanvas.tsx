"use client";

import { AdaptiveDpr, Detailed, OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { animate, motionValue } from "motion";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
} from "react";
import * as THREE from "three";
import type { TwinAsset, TwinSnapshot } from "@/types/twin";
import { modelKind, recordedAlarmState } from "./twinSemantics";

type Vec3 = [number, number, number];
type Part = "box" | "cylinder" | "sphere" | "torus";
type Finish = "body" | "dark" | "trim";

function createPalette() {
  return {
    geometry: {
      box: new THREE.BoxGeometry(1, 1, 1),
      cylinder: new THREE.CylinderGeometry(1, 1, 1, 16),
      sphere: new THREE.SphereGeometry(1, 12, 8),
      torus: new THREE.TorusGeometry(1, 0.13, 8, 24),
      ring: new THREE.RingGeometry(0.95, 1.04, 28),
    },
    material: {
      body: new THREE.MeshStandardMaterial({
        color: "#74899a",
        metalness: 0.38,
        roughness: 0.58,
      }),
      dark: new THREE.MeshStandardMaterial({
        color: "#263746",
        metalness: 0.2,
        roughness: 0.72,
      }),
      trim: new THREE.MeshStandardMaterial({
        color: "#8aa6b8",
        metalness: 0.28,
        roughness: 0.52,
      }),
      marker: new THREE.MeshBasicMaterial({ color: "#ffffff" }),
      selection: new THREE.MeshBasicMaterial({
        color: "#4eb7c5",
        side: THREE.DoubleSide,
      }),
      link: new THREE.LineBasicMaterial({
        color: "#81929e",
        transparent: true,
        opacity: 0.6,
      }),
    },
  };
}
type Palette = ReturnType<typeof createPalette>;

function Primitive({
  palette,
  shape,
  finish = "body",
  position,
  scale,
  rotation = [0, 0, 0],
}: {
  palette: Palette;
  shape: Part;
  finish?: Finish;
  position: Vec3;
  scale: Vec3;
  rotation?: Vec3;
}) {
  return (
    <mesh
      geometry={palette.geometry[shape]}
      material={palette.material[finish]}
      position={position}
      scale={scale}
      rotation={rotation}
      dispose={null}
    />
  );
}

function EquipmentModel({
  palette: p,
  assetType,
  low = false,
}: {
  palette: Palette;
  assetType: string | null;
  low?: boolean;
}) {
  const kind = modelKind(assetType);
  return (
    <group dispose={null}>
      <Primitive
        palette={p}
        shape="box"
        finish="dark"
        position={[0, 0.09, 0]}
        scale={[1.8, 0.18, 1.25]}
      />
      {low ? (
        <Primitive
          palette={p}
          shape={kind === "vessel" ? "cylinder" : "box"}
          position={[0, 0.85, 0]}
          scale={[0.75, 1.3, 0.65]}
        />
      ) : kind === "pump" || kind === "compressor" ? (
        <>
          <Primitive
            palette={p}
            shape="cylinder"
            position={[-0.43, 0.56, 0]}
            scale={[0.36, 0.78, 0.36]}
            rotation={[0, 0, Math.PI / 2]}
          />
          <Primitive
            palette={p}
            shape="sphere"
            position={[0.46, 0.58, 0]}
            scale={[0.45, 0.42, 0.38]}
          />
          <Primitive
            palette={p}
            shape="cylinder"
            finish="dark"
            position={[0.04, 0.56, 0]}
            scale={[0.14, 0.24, 0.14]}
            rotation={[0, 0, Math.PI / 2]}
          />
          <Primitive
            palette={p}
            shape="cylinder"
            finish="trim"
            position={[0.46, 1.02, 0]}
            scale={[0.14, 0.42, 0.14]}
          />
        </>
      ) : kind === "vessel" ? (
        <>
          <Primitive
            palette={p}
            shape="cylinder"
            position={[0, 0.93, 0]}
            scale={[0.55, 1.22, 0.55]}
          />
          <Primitive
            palette={p}
            shape="sphere"
            finish="trim"
            position={[0, 1.54, 0]}
            scale={[0.55, 0.22, 0.55]}
          />
          <Primitive
            palette={p}
            shape="sphere"
            position={[0, 0.32, 0]}
            scale={[0.55, 0.16, 0.55]}
          />
          <Primitive
            palette={p}
            shape="cylinder"
            finish="dark"
            position={[0, 1.82, 0]}
            scale={[0.12, 0.18, 0.12]}
          />
        </>
      ) : kind === "exchanger" ? (
        <>
          <Primitive
            palette={p}
            shape="cylinder"
            position={[0, 0.65, 0]}
            scale={[0.4, 1.38, 0.4]}
            rotation={[0, 0, Math.PI / 2]}
          />
          {[-0.71, 0.71].map((x) => (
            <Primitive
              key={x}
              palette={p}
              shape="cylinder"
              finish="trim"
              position={[x, 0.65, 0]}
              scale={[0.43, 0.13, 0.43]}
              rotation={[0, 0, Math.PI / 2]}
            />
          ))}
        </>
      ) : kind === "valve" ? (
        <>
          <Primitive
            palette={p}
            shape="cylinder"
            position={[0, 0.5, 0]}
            scale={[0.22, 1.35, 0.22]}
            rotation={[0, 0, Math.PI / 2]}
          />
          <Primitive
            palette={p}
            shape="sphere"
            finish="trim"
            position={[0, 0.5, 0]}
            scale={[0.34, 0.3, 0.34]}
          />
          <Primitive
            palette={p}
            shape="cylinder"
            position={[0, 0.87, 0]}
            scale={[0.08, 0.4, 0.08]}
          />
          <Primitive
            palette={p}
            shape="torus"
            finish="dark"
            position={[0, 1.08, 0]}
            scale={[0.25, 0.25, 0.25]}
            rotation={[Math.PI / 2, 0, 0]}
          />
        </>
      ) : kind === "well" ? (
        <>
          <Primitive
            palette={p}
            shape="cylinder"
            position={[0, 0.67, 0]}
            scale={[0.19, 0.96, 0.19]}
          />
          <Primitive
            palette={p}
            shape="box"
            finish="trim"
            position={[0, 1.13, 0]}
            scale={[0.6, 0.22, 0.38]}
          />
        </>
      ) : (
        <Primitive
          palette={p}
          shape="box"
          position={[0, 0.62, 0]}
          scale={[1.05, 0.88, 0.7]}
        />
      )}
    </group>
  );
}

function Equipment({
  asset,
  position,
  palette,
  selected,
  reduced,
  onSelect,
}: {
  asset: TwinAsset;
  position: Vec3;
  palette: Palette;
  selected: boolean;
  reduced: boolean;
  onSelect: (id: string) => void;
}) {
  const group = useRef<THREE.Group>(null);
  const invalidate = useThree((s) => s.invalidate);

  useEffect(() => {
    const target = group.current;
    if (!target) return;
    const destination = selected ? 1.045 : 1;
    if (reduced) {
      target.scale.setScalar(destination);
      invalidate();
      return;
    }
    // Single Motion driver invalidating the demand renderer only while settling.
    const value = motionValue(target.scale.x);
    const unsubscribe = value.on("change", (latest) => {
      target.scale.setScalar(latest);
      invalidate();
    });
    invalidate();
    const control = animate(value, destination, {
      type: "spring",
      stiffness: 220,
      damping: 30,
    });
    return () => {
      control.stop();
      unsubscribe();
    };
  }, [selected, reduced, invalidate]);

  return (
    <group
      position={position}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(asset.asset_id);
      }}
    >
      <group ref={group} dispose={null}>
        <Detailed distances={[0, 20]}>
          <EquipmentModel palette={palette} assetType={asset.asset_type} />
          <EquipmentModel palette={palette} assetType={asset.asset_type} low />
        </Detailed>
        {selected && (
          <mesh
            geometry={palette.geometry.ring}
            material={palette.material.selection}
            position={[0, 0.055, 0]}
            rotation={[-Math.PI / 2, 0, 0]}
            dispose={null}
          />
        )}
      </group>
    </group>
  );
}

function buildPositionMap(assetIds: string[]) {
  const columns = Math.max(1, Math.ceil(Math.sqrt(assetIds.length)));
  const rows = Math.max(1, Math.ceil(assetIds.length / columns));
  const result = new Map<string, Vec3>();
  assetIds.forEach((id, i) => {
    const x = ((i % columns) - (columns - 1) / 2) * 3.0;
    const z = (Math.floor(i / columns) - (rows - 1) / 2) * 2.6;
    result.set(id, [x, 0, z]);
  });
  return result;
}

function StatusMarkers({
  assets,
  positions,
  palette,
  stale,
  onSelect,
}: {
  assets: TwinAsset[];
  positions: Map<string, Vec3>;
  palette: Palette;
  stale: boolean;
  onSelect: (id: string) => void;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const invalidate = useThree((s) => s.invalidate);

  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const matrix = new THREE.Matrix4();
    const color = new THREE.Color();
    assets.forEach((asset, i) => {
      const position = positions.get(asset.asset_id);
      if (!position) return;
      matrix.makeScale(0.13, 0.13, 0.13);
      matrix.setPosition(position[0] + 0.75, 2.08, position[2]);
      mesh.setMatrixAt(i, matrix);
      mesh.setColorAt(i, color.set(recordedAlarmState(asset, stale).color));
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
    invalidate();
  }, [assets, positions, stale, invalidate]);

  return (
    <instancedMesh
      key={assets.length}
      ref={ref}
      args={[palette.geometry.sphere, palette.material.marker, assets.length]}
      dispose={null}
      onClick={(event) => {
        event.stopPropagation();
        if (event.instanceId !== undefined) {
          const asset = assets[event.instanceId];
          if (asset) onSelect(asset.asset_id);
        }
      }}
    />
  );
}

function RegistryLinks({
  snapshot,
  positions,
  palette,
}: {
  snapshot: TwinSnapshot;
  positions: Map<string, Vec3>;
  palette: Palette;
}) {
  const geometry = useMemo(() => {
    const vertices: number[] = [];
    for (const r of snapshot.relationships) {
      const from = positions.get(r.source_asset_id);
      const to = positions.get(r.target_asset_id);
      if (!from || !to) continue;
      vertices.push(from[0], 0.22, from[2], to[0], 0.22, to[2]);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute(
      "position",
      new THREE.BufferAttribute(new Float32Array(vertices), 3),
    );
    return geo;
  }, [snapshot.relationships, positions]);

  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <lineSegments
      geometry={geometry}
      material={palette.material.link}
      dispose={null}
    />
  );
}

function ContextGuard({ onFailure }: { onFailure: () => void }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    const lost = (event: Event) => {
      event.preventDefault();
      onFailure();
    };
    const canvas = gl.domElement;
    canvas.addEventListener("webglcontextlost", lost);
    return () => canvas.removeEventListener("webglcontextlost", lost);
  }, [gl, onFailure]);
  return null;
}

function TwinScene({
  snapshot,
  selected,
  onSelect,
  reduced,
  stale,
  onFailure,
}: TwinCanvasProps) {
  const palette = useMemo(createPalette, []);
  useEffect(
    () => () => {
      Object.values(palette.geometry).forEach((g) => g.dispose());
      Object.values(palette.material).forEach((m) => m.dispose());
    },
    [palette],
  );

  // Key layout on stable asset ID order so alarm count refreshes never re-layout.
  const layoutKey = snapshot.assets.map((a) => a.asset_id).join("\0");
  const positions = useMemo(
    () => buildPositionMap(layoutKey ? layoutKey.split("\0") : []),
    [layoutKey],
  );

  return (
    <>
      <color attach="background" args={["#101923"]} />
      <ambientLight intensity={0.95} />
      <directionalLight position={[5, 9, 6]} intensity={2} />
      <directionalLight position={[-4, 4, -5]} intensity={0.65} />
      <gridHelper args={[38, 38, "#273a4c", "#1c2d3d"]} />
      <RegistryLinks
        snapshot={snapshot}
        positions={positions}
        palette={palette}
      />
      {snapshot.assets.map((asset) => {
        const position = positions.get(asset.asset_id);
        if (!position) return null;
        return (
          <Equipment
            key={asset.asset_id}
            asset={asset}
            position={position}
            palette={palette}
            selected={asset.asset_id === selected}
            reduced={reduced}
            onSelect={onSelect}
          />
        );
      })}
      <StatusMarkers
        assets={snapshot.assets}
        positions={positions}
        palette={palette}
        stale={stale}
        onSelect={onSelect}
      />
      <OrbitControls
        makeDefault
        target={[0, 0, 0]}
        enableDamping={!reduced}
        enablePan
        regress
        minDistance={5}
        maxDistance={52}
        maxPolarAngle={Math.PI / 2.1}
      />
      <AdaptiveDpr />
      <ContextGuard onFailure={onFailure} />
    </>
  );
}

export interface TwinCanvasProps {
  snapshot: TwinSnapshot;
  selected: string | null;
  stale: boolean;
  reduced: boolean;
  onSelect: (id: string) => void;
  onFailure: () => void;
}

export default function TwinCanvas(props: TwinCanvasProps) {
  const handleFailure = useCallback(() => props.onFailure(), [props.onFailure]);
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 1.5]}
      camera={{ position: [10.5, 12.5, 14], fov: 42, near: 0.1, far: 100 }}
      gl={{ antialias: false, powerPreference: "default" }}
      performance={{ min: 0.65, debounce: 250 }}
      fallback={<p>3D unavailable. Use the equipment list below.</p>}
    >
      <TwinScene {...props} onFailure={handleFailure} />
    </Canvas>
  );
}
