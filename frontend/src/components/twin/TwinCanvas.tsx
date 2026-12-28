"use client";

import { useEffect, useMemo } from "react";
import { Canvas } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import type { TwinAsset, TwinSnapshot } from "@/types/twin";

function kind(assetType: string | null) {
  const value = (assetType ?? "").toLowerCase();
  if (value.includes("pump")) return "pump";
  if (value.includes("compressor")) return "compressor";
  if (value.includes("vessel") || value.includes("tank")) return "vessel";
  if (value.includes("exchanger")) return "exchanger";
  if (value.includes("valve")) return "valve";
  if (value.includes("well")) return "well";
  return "generic";
}

function Equipment({
  asset,
  position,
  selected,
  stale,
  onSelect,
}: {
  asset: TwinAsset;
  position: [number, number, number];
  selected: boolean;
  stale: boolean;
  onSelect: (assetId: string) => void;
}) {
  const type = kind(asset.asset_type);
  const color = stale
    ? "#657282"
    : asset.critical_count > 0
      ? "#f05d70"
      : asset.high_count > 0
        ? "#ff875f"
        : asset.active_count > 0
          ? "#ffb547"
          : "#8094a3";

  return (
    <group
      position={position}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(asset.asset_id);
      }}
    >
      <mesh position={[0, 0.08, 0]} castShadow={false}>
        <boxGeometry args={[1.8, 0.16, 1.25]} />
        <meshStandardMaterial color="#263746" metalness={0.2} roughness={0.72} />
      </mesh>
      {type === "vessel" ? (
        <mesh position={[0, 0.95, 0]}>
          <cylinderGeometry args={[0.55, 0.55, 1.8, 16]} />
          <meshStandardMaterial color="#74899a" metalness={0.38} roughness={0.58} />
        </mesh>
      ) : type === "pump" || type === "compressor" ? (
        <>
          <mesh position={[-0.43, 0.56, 0]} rotation={[0, 0, Math.PI / 2]}>
            <cylinderGeometry args={[0.36, 0.36, 0.78, 16]} />
            <meshStandardMaterial color="#74899a" metalness={0.38} roughness={0.58} />
          </mesh>
          <mesh position={[0.46, 0.58, 0]}>
            <sphereGeometry args={[0.45, 12, 8]} />
            <meshStandardMaterial color="#74899a" metalness={0.38} roughness={0.58} />
          </mesh>
        </>
      ) : (
        <mesh position={[0, 0.62, 0]}>
          <boxGeometry args={[1.05, 0.88, 0.7]} />
          <meshStandardMaterial color="#74899a" metalness={0.38} roughness={0.58} />
        </mesh>
      )}
      <mesh position={[0.75, 2.08, 0]}>
        <sphereGeometry args={[0.13, 8, 6]} />
        <meshBasicMaterial color={color} />
      </mesh>
      {selected && (
        <mesh position={[0, 0.055, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.95, 1.03, 24]} />
          <meshBasicMaterial color="#4eb7c5" side={THREE.DoubleSide} />
        </mesh>
      )}
    </group>
  );
}

function RegistryLinks({
  snapshot,
  positions,
}: {
  snapshot: TwinSnapshot;
  positions: Map<string, [number, number, number]>;
}) {
  const points = useMemo(() => {
    const values: number[] = [];
    snapshot.relationships.forEach((relationship) => {
      const source = positions.get(relationship.source_asset_id);
      const target = positions.get(relationship.target_asset_id);
      if (source && target)
        values.push(source[0], 0.22, source[2], target[0], 0.22, target[2]);
    });
    return new Float32Array(values);
  }, [snapshot.relationships, positions]);
  const geometry = useMemo(() => {
    const result = new THREE.BufferGeometry();
    result.setAttribute("position", new THREE.BufferAttribute(points, 3));
    return result;
  }, [points]);
  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <lineSegments geometry={geometry}>
      <lineBasicMaterial color="#81929e" transparent opacity={0.6} />
    </lineSegments>
  );
}

export default function TwinCanvas({
  snapshot,
  selected,
  stale,
  onSelect,
}: {
  snapshot: TwinSnapshot;
  selected: string | null;
  stale: boolean;
  onSelect: (assetId: string) => void;
}) {
  const columns = Math.max(1, Math.ceil(Math.sqrt(snapshot.assets.length)));
  const positions = useMemo(() => {
    const result = new Map<string, [number, number, number]>();
    snapshot.assets.forEach((asset, index) => {
      const row = Math.floor(index / columns);
      const column = index % columns;
      result.set(asset.asset_id, [
        (column - (columns - 1) / 2) * 3,
        0,
        (row - (Math.ceil(snapshot.assets.length / columns) - 1) / 2) * 2.6,
      ]);
    });
    return result;
  }, [snapshot.assets, columns]);

  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 1.5]}
      camera={{ position: [14, 17, 19], fov: 42, near: 0.1, far: 100 }}
      gl={{ antialias: false, powerPreference: "default" }}
    >
      <color attach="background" args={["#101923"]} />
      <ambientLight intensity={0.95} />
      <directionalLight position={[5, 9, 6]} intensity={2} />
      <gridHelper args={[38, 38, "#273a4c", "#1c2d3d"]} />
      <RegistryLinks snapshot={snapshot} positions={positions} />
      {snapshot.assets.map((asset) => (
        <Equipment
          key={asset.asset_id}
          asset={asset}
          position={positions.get(asset.asset_id)!}
          selected={selected === asset.asset_id}
          stale={stale}
          onSelect={onSelect}
        />
      ))}
      {stale && null}
      <OrbitControls makeDefault enableDamping={false} minDistance={5} maxDistance={52} />
    </Canvas>
  );
}
