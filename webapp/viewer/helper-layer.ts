import * as THREE from 'three';
import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import type { XYZ } from '../../contracts/layout';
import { mriMmToDisplay } from '../lib/fixed64-results.ts';
import { STANDARD64_EQUATOR } from '../lib/head-measurements.ts';
import { releaseGroup } from './resources.ts';

export type NearestNeighborPair = {
  fromIndex: number;
  toIndex: number;
  fromLabel: string;
  toLabel: string;
  fromMm: XYZ;
  toMm: XYZ;
  distanceMm: number;
};

export type NearestSpacingSummary = {
  activeCount: number;
  minDistanceMm: number;
  maxNearestDistanceMm: number;
  meanNearestDistanceMm: number;
  bottleneckPair: NearestNeighborPair;
  /** Deduplicated undirected nearest-neighbor chords (fromIndex < toIndex). */
  chords: NearestNeighborPair[];
};

const FIDUCIAL_SPECS = [
  { id: 'Nz', color: '#d97706' },
  { id: 'LPA', color: '#0d9488' },
  { id: 'RPA', color: '#0d9488' },
  { id: 'Iz', color: '#d97706' },
] as const;

function euclideanMm(a: XYZ, b: XYZ): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

/**
 * Pure read-only 3D Euclidean nearest-neighbor spacing summary across active electrodes (mm).
 * Returns null when fewer than 2 finite coordinates are active.
 */
export function computeNearestNeighborSpacing(
  pointsMm: readonly XYZ[],
  labels?: readonly string[],
): NearestSpacingSummary | null {
  const valid: { index: number; xyz: XYZ; label: string }[] = [];
  for (let i = 0; i < pointsMm.length; i++) {
    const p = pointsMm[i];
    if (
      Array.isArray(p) &&
      p.length === 3 &&
      Number.isFinite(p[0]) &&
      Number.isFinite(p[1]) &&
      Number.isFinite(p[2])
    ) {
      valid.push({
        index: i,
        xyz: [p[0], p[1], p[2]],
        label: labels?.[i]?.trim() ? labels[i] : `E${i + 1}`,
      });
    }
  }
  if (valid.length < 2) return null;

  const chordMap = new Map<string, NearestNeighborPair>();
  let bottleneck: NearestNeighborPair | null = null;
  let sumNearest = 0;
  let maxNearest = 0;

  for (let a = 0; a < valid.length; a++) {
    let bestIdx = -1;
    let bestDist = Infinity;
    for (let b = 0; b < valid.length; b++) {
      if (a === b) continue;
      const d = euclideanMm(valid[a].xyz, valid[b].xyz);
      if (d < bestDist - 1e-9) {
        bestDist = d;
        bestIdx = b;
      }
    }
    if (bestIdx < 0 || !Number.isFinite(bestDist)) continue;
    sumNearest += bestDist;
    if (bestDist > maxNearest) maxNearest = bestDist;

    const first = a < bestIdx ? valid[a] : valid[bestIdx];
    const second = a < bestIdx ? valid[bestIdx] : valid[a];
    const key = `${first.index}:${second.index}`;
    let pair = chordMap.get(key);
    if (!pair) {
      pair = {
        fromIndex: first.index,
        toIndex: second.index,
        fromLabel: first.label,
        toLabel: second.label,
        fromMm: first.xyz,
        toMm: second.xyz,
        distanceMm: bestDist,
      };
      chordMap.set(key, pair);
    }
    if (
      !bottleneck ||
      pair.distanceMm < bottleneck.distanceMm - 1e-9 ||
      (Math.abs(pair.distanceMm - bottleneck.distanceMm) <= 1e-9 &&
        (pair.fromIndex < bottleneck.fromIndex ||
          (pair.fromIndex === bottleneck.fromIndex &&
            pair.toIndex < bottleneck.toIndex)))
    ) {
      bottleneck = pair;
    }
  }

  if (!bottleneck) return null;
  return {
    activeCount: valid.length,
    minDistanceMm: bottleneck.distanceMm,
    maxNearestDistanceMm: maxNearest,
    meanNearestDistanceMm: sumNearest / valid.length,
    bottleneckPair: bottleneck,
    chords: [...chordMap.values()],
  };
}

function makeBadgeSprite(text: string, borderColor: string): THREE.Sprite | null {
  if (typeof document === 'undefined') return null;
  const badgeCanvas = document.createElement('canvas');
  badgeCanvas.width = 144;
  badgeCanvas.height = 64;
  const ctx = badgeCanvas.getContext('2d');
  if (!ctx) return null;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, badgeCanvas.width, badgeCanvas.height);
  ctx.strokeStyle = borderColor;
  ctx.lineWidth = 8;
  ctx.strokeRect(4, 4, badgeCanvas.width - 8, badgeCanvas.height - 8);
  ctx.fillStyle = '#182c3a';
  ctx.font = 'bold 34px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, badgeCanvas.width / 2, badgeCanvas.height / 2 + 1);
  const texture = new THREE.CanvasTexture(badgeCanvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: texture,
      depthTest: false,
      depthWrite: false,
      toneMapped: false,
    }),
  );
  sprite.scale.set(0.13, 0.058, 1);
  sprite.renderOrder = 14;
  return sprite;
}

/**
 * Read-only 3D visual helper overlays (anatomical fiducials + 20-point equator loop,
 * and active nearest-neighbor spacing chords + global bottleneck highlight).
 *
 * Neither group is registered with the scene's interactive raycaster targets,
 * and both allocate zero GPU geometries while disabled (default false).
 */
export function createHelperLayer(
  scene: THREE.Scene,
  scalpGeometry: THREE.BufferGeometry,
  canvas: HTMLCanvasElement,
  invalidate: () => void,
) {
  const group = new THREE.Group();
  group.name = 'helper-overlays';
  const anatomicalGroup = new THREE.Group();
  anatomicalGroup.name = 'anatomical-guides';
  const spacingGroup = new THREE.Group();
  spacingGroup.name = 'spacing-guides';
  group.add(anatomicalGroup, spacingGroup);
  scene.add(group);

  let showAnatomical = false;
  let showSpacing = false;
  let currentPointsMm: XYZ[] = [];
  let currentLabels: string[] = [];
  let currentSummary: NearestSpacingSummary | null = null;
  let spacingListener: ((summary: NearestSpacingSummary | null) => void) | undefined;
  let lastSummarySignature = 'null';

  canvas.dataset.anatomicalGuides = 'off';
  canvas.dataset.spacingGuides = 'off';

  const liftedDisplayPosition = (xyzMm: XYZ, liftDisplay = 0.015): THREE.Vector3 => {
    const pos = new THREE.Vector3(...mriMmToDisplay(xyzMm));
    const vertices = scalpGeometry.getAttribute('position');
    const normals = scalpGeometry.getAttribute('normal');
    if (!vertices || !normals || vertices.count === 0) {
      return pos.clone().addScaledVector(pos.clone().normalize(), liftDisplay);
    }
    let best = 0;
    let bestD2 = Infinity;
    for (let i = 0; i < vertices.count; i++) {
      const dx = vertices.getX(i) - pos.x;
      const dy = vertices.getY(i) - pos.y;
      const dz = vertices.getZ(i) - pos.z;
      const d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < bestD2) {
        bestD2 = d2;
        best = i;
      }
    }
    const normal = new THREE.Vector3(
      normals.getX(best),
      normals.getY(best),
      normals.getZ(best),
    );
    if (normal.lengthSq() < 1e-12) {
      normal.copy(pos).normalize();
    } else {
      normal.normalize();
    }
    return pos.addScaledVector(normal, liftDisplay);
  };

  const emitSummary = (next: NearestSpacingSummary | null) => {
    const sig = next
      ? `${next.activeCount}:${next.minDistanceMm.toFixed(4)}:${next.bottleneckPair.fromLabel}:${next.bottleneckPair.toLabel}`
      : 'null';
    if (sig === lastSummarySignature) return;
    lastSummarySignature = sig;
    spacingListener?.(next);
  };

  const rebuildAnatomical = () => {
    releaseGroup(anatomicalGroup);
    if (!showAnatomical) return;

    const nativeLandmarks = mapping.landmarks.native_mm as Record<string, number[]>;
    const fiducialDisplay = new Map<string, THREE.Vector3>();

    for (const spec of FIDUCIAL_SPECS) {
      const raw = nativeLandmarks[spec.id];
      if (!raw || raw.length !== 3) continue;
      const xyzMm: XYZ = [raw[0], raw[1], raw[2]];
      const pos = liftedDisplayPosition(xyzMm, 0.018);
      fiducialDisplay.set(spec.id, pos);

      const marker = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.026, 0),
        new THREE.MeshStandardMaterial({
          color: spec.color,
          roughness: 0.35,
          metalness: 0.15,
        }),
      );
      marker.position.copy(pos);
      marker.renderOrder = 11;
      anatomicalGroup.add(marker);

      const radialOut = pos.clone().normalize();
      const sprite = makeBadgeSprite(spec.id, spec.color);
      if (sprite) {
        sprite.position.copy(pos).addScaledVector(radialOut, 0.075);
        anatomicalGroup.add(sprite);
      }
    }

    // Cranial reference chords (Nz-Iz sagittal & LPA-RPA inter-auricular).
    const nz = fiducialDisplay.get('Nz');
    const iz = fiducialDisplay.get('Iz');
    const lpa = fiducialDisplay.get('LPA');
    const rpa = fiducialDisplay.get('RPA');
    for (const [p1, p2] of [
      [nz, iz],
      [lpa, rpa],
    ] as const) {
      if (!p1 || !p2) continue;
      const axisLine = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([p1, p2]),
        new THREE.LineDashedMaterial({
          color: '#0d9488',
          dashSize: 0.03,
          gapSize: 0.02,
          transparent: true,
          opacity: 0.65,
          depthTest: false,
        }),
      );
      axisLine.computeLineDistances();
      axisLine.renderOrder = 9;
      anatomicalGroup.add(axisLine);
    }

    // Closed 20-electrode 3D tape-circumference equator ring (STANDARD64_EQUATOR).
    const stdNames = mapping.golden.standard64.names;
    const stdXyz = mapping.golden.standard64.xyz_mm;
    const equatorPoints: THREE.Vector3[] = [];
    for (const name of STANDARD64_EQUATOR) {
      const idx = stdNames.indexOf(name);
      const raw = idx >= 0 ? stdXyz[idx] : undefined;
      if (!raw || raw.length !== 3) continue;
      equatorPoints.push(liftedDisplayPosition([raw[0], raw[1], raw[2]], 0.014));
    }
    if (equatorPoints.length >= 3) {
      const loop = new THREE.LineLoop(
        new THREE.BufferGeometry().setFromPoints(equatorPoints),
        new THREE.LineBasicMaterial({
          color: '#d97706',
          transparent: true,
          opacity: 0.9,
        }),
      );
      loop.renderOrder = 10;
      anatomicalGroup.add(loop);

      const beadGeom = new THREE.SphereGeometry(0.01, 8, 6);
      const beadMat = new THREE.MeshBasicMaterial({ color: '#f59e0b' });
      for (const pt of equatorPoints) {
        const bead = new THREE.Mesh(beadGeom, beadMat);
        bead.position.copy(pt);
        anatomicalGroup.add(bead);
      }
    }
  };

  const rebuildSpacing = () => {
    releaseGroup(spacingGroup);
    if (!showSpacing || !currentSummary) return;

    const { bottleneckPair, chords } = currentSummary;
    const regularPositions: number[] = [];

    for (const chord of chords) {
      const isBottleneck =
        chord.fromIndex === bottleneckPair.fromIndex &&
        chord.toIndex === bottleneckPair.toIndex;
      if (isBottleneck) continue;
      const a = liftedDisplayPosition(chord.fromMm, 0.016);
      const b = liftedDisplayPosition(chord.toMm, 0.016);
      regularPositions.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }

    if (regularPositions.length > 0) {
      const geom = new THREE.BufferGeometry();
      geom.setAttribute(
        'position',
        new THREE.Float32BufferAttribute(regularPositions, 3),
      );
      const segments = new THREE.LineSegments(
        geom,
        new THREE.LineBasicMaterial({
          color: '#0284c7',
          transparent: true,
          opacity: 0.68,
        }),
      );
      segments.renderOrder = 10;
      spacingGroup.add(segments);
    }

    // Highlight global minimum-distance bottleneck pair.
    const bStart = liftedDisplayPosition(bottleneckPair.fromMm, 0.02);
    const bEnd = liftedDisplayPosition(bottleneckPair.toMm, 0.02);
    const bottleneckLine = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([bStart, bEnd]),
      new THREE.LineBasicMaterial({
        color: '#e11d48',
        depthTest: false,
      }),
    );
    bottleneckLine.renderOrder = 13;
    spacingGroup.add(bottleneckLine);

    const endpointGeom = new THREE.SphereGeometry(0.018, 10, 8);
    const endpointMat = new THREE.MeshBasicMaterial({
      color: '#e11d48',
      depthTest: false,
    });
    for (const pt of [bStart, bEnd]) {
      const marker = new THREE.Mesh(endpointGeom, endpointMat);
      marker.position.copy(pt);
      marker.renderOrder = 13;
      spacingGroup.add(marker);
    }

    const mid = bStart.clone().add(bEnd).multiplyScalar(0.5);
    const badge = makeBadgeSprite(
      `${bottleneckPair.distanceMm.toFixed(1)} mm`,
      '#e11d48',
    );
    if (badge) {
      badge.position.copy(mid).addScaledVector(mid.clone().normalize(), 0.065);
      spacingGroup.add(badge);
    }
  };

  return {
    group,
    get spacingSummary() {
      return currentSummary;
    },
    get anatomicalVisible() {
      return showAnatomical;
    },
    get spacingVisible() {
      return showSpacing;
    },
    setSpacingListener(
      listener: ((summary: NearestSpacingSummary | null) => void) | undefined,
    ) {
      spacingListener = listener;
      if (listener) {
        lastSummarySignature = '';
        emitSummary(currentSummary);
      }
    },
    setPoints(pointsMm: readonly XYZ[], labels: readonly string[]) {
      currentPointsMm = pointsMm.map((p) => [p[0], p[1], p[2]]);
      currentLabels = [...labels];
      currentSummary = computeNearestNeighborSpacing(currentPointsMm, currentLabels);
      canvas.dataset.minSpacingMm = currentSummary
        ? currentSummary.minDistanceMm.toFixed(3)
        : '';
      emitSummary(currentSummary);
      if (showSpacing) {
        rebuildSpacing();
      }
    },
    setAnatomicalGuides(value: boolean) {
      const next = Boolean(value);
      if (next === showAnatomical) return;
      showAnatomical = next;
      canvas.dataset.anatomicalGuides = showAnatomical ? 'on' : 'off';
      rebuildAnatomical();
      invalidate();
    },
    setSpacingGuides(value: boolean) {
      const next = Boolean(value);
      if (next === showSpacing) return;
      showSpacing = next;
      canvas.dataset.spacingGuides = showSpacing ? 'on' : 'off';
      rebuildSpacing();
      invalidate();
    },
  };
}
