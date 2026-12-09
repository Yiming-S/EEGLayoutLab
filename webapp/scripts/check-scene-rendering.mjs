/** Exercise display events with the actual scene and layers, without WebGL. */
import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { computeNearestNeighborSpacing } from '../lib/anatomical-head-scene.ts';
import { sceneFixture } from './helpers/viewer-fixture.mjs';

await test('signal color and selection changes repaint a stationary scene once', t => {
  const f = sceneFixture(t);
  try {
    f.scene.setLayout({ regionCount: 1, allocation: [64], domainMode: 'whole_surface', radiusCm: 1,
      recordedLayout: { id: 'display-test', xyzMm: Array.from({ length: 64 }, () => [100, 0, 0]),
        regionIndices: Array(64).fill(0), referenceXyzMm: Array.from({ length: 64 }, () => [100, 0, 0]) } });
    f.settle();
    const count = Number(f.canvas.dataset.renderCount);
    const position = f.draws.at(-2).position.clone();
    f.scene.setSignals({ electrodeValues: Array(64).fill(.5), potentialLimit: 1, selectedElectrode: 7 });
    assert.equal(f.queue.size, 1);
    f.settle();
    assert.equal(Number(f.canvas.dataset.renderCount), count + 1);
    assert.equal(f.canvas.dataset.potentialCount, '64');
    assert.equal(f.canvas.dataset.selectedElectrode, '7');
    assert.ok(f.draws.at(-2).position.distanceTo(position) < 1e-12, 'signal updates do not move the camera');
  } finally { f.scene.dispose(); }
});

await test('offscreen and hidden-tab resizes pause rendering, then restore both viewports after focus', t => {
  const f = sceneFixture(t);
  try {
    f.scene.setLayout({ regionCount: 1, allocation: [3], domainMode: 'whole_surface', radiusCm: 1 });
    f.settle();
    f.intersections[0].callback([{ isIntersecting: false, intersectionRatio: 0 }]);
    const count = Number(f.canvas.dataset.renderCount);
    f.host.clientWidth = 1200; f.host.clientHeight = 800;
    f.resizes[0].callback(); f.scene.focusRegion(0); f.scene.setRearView(false); f.scene.setRearView(true);
    f.settle();
    assert.equal(Number(f.canvas.dataset.renderCount), count);
    assert.equal(f.canvas.dataset.renderPaused, 'true');
    f.document.hidden = true;
    f.intersections[0].callback([{ isIntersecting: true, intersectionRatio: 1 }]);
    f.resizes[0].callback(); f.settle();
    assert.equal(Number(f.canvas.dataset.renderCount), count, 'visible bounds do not override a hidden tab');
    f.document.hidden = false;
    f.document.dispatchEvent(new Event('visibilitychange'));
    f.settle();
    assert.equal(f.canvas.dataset.renderPaused, 'false');
    assert.equal(f.canvas.dataset.rearView, 'visible');
    assert.ok(Number(f.canvas.dataset.renderCount) > count);
    assert.deepEqual(f.viewports.at(-2), [1028, 608, 160, 180]);
    assert.deepEqual(f.viewports.at(-1), [0, 0, 1200, 800]);
    assert.equal(f.draws.at(-2).camera.aspect, 1.5);
    assert.equal(f.draws.at(-1).camera.aspect, 160 / 180);
    // Returning from a fullscreen-sized viewport retains a valid rear inset.
    f.host.clientWidth = 800; f.host.clientHeight = 400; f.resizes[0].callback(); f.settle();
    assert.deepEqual(f.viewports.at(-2), [628, 208, 160, 180]);
    assert.deepEqual(f.viewports.at(-1), [0, 0, 800, 400]);
  } finally { f.scene.dispose(); }
  assert.equal(f.queue.size, 0);
  assert.equal(f.resizes[0].disconnected, true);
  assert.equal(f.intersections[0].disconnected, true);
  assert.equal(f.canvas.removed, true);
});

await test('signal potentials color 8-63 electrode candidate layouts matching their contact count', t => {
  const f = sceneFixture(t);
  try {
    f.scene.setLayout({
      regionCount: 2,
      allocation: [4, 4],
      domainMode: 'preset',
      radiusCm: 3.5,
      recordedLayout: {
        id: 'display-8ch',
        xyzMm: Array.from({ length: 8 }, (_, k) => [80 + k, 0, 0]),
        regionIndices: [0, 0, 0, 0, 1, 1, 1, 1],
        referenceXyzMm: Array.from({ length: 64 }, () => [100, 0, 0]),
      },
    });
    f.settle();
    f.scene.setSignals({
      electrodeValues: [-1, -0.5, 0, 0.5, 1, 0.25, -0.25, 0.8],
      potentialLimit: 1,
      selectedElectrode: 2,
    });
    f.settle();
    assert.equal(f.canvas.dataset.potentialCount, '8');
    assert.equal(f.canvas.dataset.selectedElectrode, '2');
    // Mismatched value length falls back to neutral (0 colored contacts).
    f.scene.setSignals({ electrodeValues: [0.5, -0.5], potentialLimit: 1 });
    f.settle();
    assert.equal(f.canvas.dataset.potentialCount, '0');
  } finally {
    f.scene.dispose();
  }
});

await test('read-only helper overlays preserve default-off render budget, active editor filtering and GPU disposal', t => {
  assert.equal(computeNearestNeighborSpacing([[10, 0, 0]]), null);
  const summary4 = computeNearestNeighborSpacing(
    [
      [80, 0, 0],
      [84.5, 0, 0],
      [100, 0, 0],
      [112, 0, 0],
    ],
    ['AF7', 'F7', 'FT7', 'T7'],
  );
  assert.ok(summary4);
  assert.equal(summary4.activeCount, 4);
  assert.ok(Math.abs(summary4.minDistanceMm - 4.5) < 1e-9);
  assert.equal(summary4.bottleneckPair.fromLabel, 'AF7');
  assert.equal(summary4.bottleneckPair.toLabel, 'F7');

  const disposedGeometries = [];
  // oxlint-disable-next-line typescript/unbound-method -- wrapper calls the original with its geometry receiver
  const origDispose = THREE.BufferGeometry.prototype.dispose;
  t.mock.method(THREE.BufferGeometry.prototype, 'dispose', function () {
    disposedGeometries.push(this);
    return origDispose.call(this);
  });

  const f = sceneFixture(t);
  try {
    const summaries = [];
    f.scene.setSpacingListener((next) => summaries.push(next));
    const xyz8 = [
      [75, 10, 10],
      [79.2, 10, 10], // bottleneck 4.2 mm (Ch1-Ch2)
      [90, 10, 10],
      [102, 10, 10],
      [-75, 10, 10],
      [-86, 10, 10],
      [-98, 10, 10],
      [-111, 10, 10],
    ];
    f.scene.setLayout({
      regionCount: 2,
      allocation: [4, 4],
      domainMode: 'preset',
      radiusCm: 3.5,
      electrodeNames: ['Ch1', 'Ch2', 'Ch3', 'Ch4', 'Ch5', 'Ch6', 'Ch7', 'Ch8'],
      recordedLayout: {
        id: 'helper-8ch',
        xyzMm: xyz8,
        regionIndices: [0, 0, 0, 0, 1, 1, 1, 1],
        referenceXyzMm: Array.from({ length: 64 }, () => [100, 0, 0]),
      },
    });
    f.settle();
    assert.equal(f.canvas.dataset.anatomicalGuides, 'off');
    assert.equal(f.canvas.dataset.spacingGuides, 'off');
    assert.equal(f.canvas.dataset.minSpacingMm, '4.200');
    assert.equal(summaries.at(-1)?.bottleneckPair.fromLabel, 'Ch1');
    assert.equal(summaries.at(-1)?.bottleneckPair.toLabel, 'Ch2');

    // Setting false when already false allocates nothing and schedules zero repaints.
    const countBefore = Number(f.canvas.dataset.renderCount);
    f.scene.setAnatomicalGuides(false);
    f.scene.setSpacingGuides(false);
    assert.equal(f.queue.size, 0);
    f.settle();
    assert.equal(Number(f.canvas.dataset.renderCount), countBefore);

    // Enabling anatomical landmarks repaints once.
    f.scene.setAnatomicalGuides(true);
    assert.equal(f.queue.size, 1);
    f.settle();
    assert.equal(f.canvas.dataset.anatomicalGuides, 'on');
    assert.equal(Number(f.canvas.dataset.renderCount), countBefore + 1);

    // Enabling nearest-neighbor spacing repaints once.
    f.scene.setSpacingGuides(true);
    assert.equal(f.queue.size, 1);
    f.settle();
    assert.equal(f.canvas.dataset.spacingGuides, 'on');
    assert.equal(Number(f.canvas.dataset.renderCount), countBefore + 2);

    // Deactivating Ch2 in editor mode updates active bottleneck pair to 11.0 mm (Ch5-Ch6).
    f.scene.setEditor({
      enabled: true,
      active: [true, false, true, true, true, true, true, true],
      selection: [],
      candidates: [
        { xyz_mm: xyz8.slice(0, 4), bank_indices: [0, 1, 2, 3] },
        { xyz_mm: xyz8.slice(4), bank_indices: [4, 5, 6, 7] },
      ],
      onSelect() {},
      onMove() {},
      onInvalid() {},
    });
    f.settle();
    assert.equal(f.canvas.dataset.minSpacingMm, '11.000');
    assert.equal(summaries.at(-1)?.activeCount, 7);
    assert.equal(summaries.at(-1)?.bottleneckPair.fromLabel, 'Ch5');
    assert.equal(summaries.at(-1)?.bottleneckPair.toLabel, 'Ch6');

    // Turning both overlays off immediately disposes their geometries via releaseGroup.
    const disposedBeforeOff = disposedGeometries.length;
    f.scene.setAnatomicalGuides(false);
    f.scene.setSpacingGuides(false);
    f.settle();
    assert.equal(f.canvas.dataset.anatomicalGuides, 'off');
    assert.equal(f.canvas.dataset.spacingGuides, 'off');
    assert.ok(
      disposedGeometries.length > disposedBeforeOff,
      'toggling overlays off immediately disposes helper geometries',
    );
  } finally {
    f.scene.dispose();
  }
});
