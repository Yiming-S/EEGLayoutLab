import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  openResearchDelivery,
  DELIVERY_INPUT_LIMIT,
} from '../features/projects/research-delivery-reader.ts';
const sha = (value) => createHash('sha256').update(value).digest('hex');
const entryId = '18358bf4-143e-4431-8456-b99328462b38';
const recordId = 'a'.repeat(64),
  annotationId = 'b'.repeat(64);
// One 64-electrode layout delivered with its pretty-printed snapshot (optionally with electrode names, or with legacy
// metrics without median and P90), built by the Python service's builder; tests/service/test_delivery.py checks
// that Node's builder makes the same bytes from the same inputs.
const fixtures = resolve(
  import.meta.dirname,
  '../../tests/service/fixtures/delivery',
);
function fixture({ named = false, legacy = false } = {}) {
  if (named && legacy) throw new Error('No named legacy delivery fixture.');
  const name = named ? 'reader-named' : legacy ? 'reader-legacy' : 'reader';
  return JSON.parse(readFileSync(resolve(fixtures, `${name}.json`), 'utf8'));
}
function rehash(value) {
  for (const file of value.files) {
    file.size_bytes = Buffer.byteLength(file.content);
    file.sha256 = sha(file.content);
  }
  for (const record of value.records)
    record.snapshot_sha256 = value.files.find(
      (file) => file.path === record.path,
    )?.sha256;
  const { manifest_sha256: _checksum, files, ...metadata } = value;
  value.manifest_sha256 = sha(
    JSON.stringify({
      ...metadata,
      files: files.map(({ content: _content, ...file }) => file),
    }),
  );
  return value;
}
for (const options of [{}, { named: true }, { legacy: true }])
  void test(`delivery reader preserves original text and numerical values ${JSON.stringify(options)}`, async () => {
    const bundle = fixture(options),
      raw = JSON.stringify(bundle, null, 2) + '\n';
    const opened = await openResearchDelivery(raw);
    assert.equal(opened.original_text, raw);
    assert.equal(opened.entries[0].snapshot_json, bundle.files[1].content);
    assert.deepEqual(
      opened.entries[0].snapshot.payload,
      JSON.parse(bundle.files[1].content).payload,
    );
    assert.equal(
      opened.entries[0].entry.notes,
      '<script>never executed</script>',
    );
    assert.equal(
      opened.project.entries[0].annotation_id,
      options.named ? annotationId : undefined,
    );
  });
for (const [name, mutate] of [
  [
    'content',
    (b) => {
      b.files[1].content += ' ';
    },
  ],
  [
    'size',
    (b) => {
      b.files[1].size_bytes++;
    },
  ],
  [
    'manifest',
    (b) => {
      b.project.notes = 'changed';
    },
  ],
  [
    'path',
    (b) => {
      b.files[1].path = '../records/file.json';
      rehash(b);
    },
  ],
  [
    'duplicate path',
    (b) => {
      b.files[1].path = 'README.md';
      rehash(b);
    },
  ],
  [
    'missing file',
    (b) => {
      b.files.pop();
      rehash(b);
    },
  ],
  [
    'credential field',
    (b) => {
      b.project.access_key = 'secret';
      rehash(b);
    },
  ],
  [
    'nonfinite coordinate',
    (b) => {
      const s = JSON.parse(b.files[1].content);
      s.payload.record.layout.xyzMm[0][0] = null;
      b.files[1].content = JSON.stringify(s);
      rehash(b);
    },
  ],
  [
    'name identity',
    (b) => {
      const s = JSON.parse(b.files[1].content);
      s.electrode_annotation.record_id = 'd'.repeat(64);
      b.files[1].content = JSON.stringify(s);
      rehash(b);
    },
  ],
  [
    'duplicate names',
    (b) => {
      const s = JSON.parse(b.files[1].content);
      s.electrode_annotation.electrode_names[1] =
        s.electrode_annotation.electrode_names[0];
      b.files[1].content = JSON.stringify(s);
      rehash(b);
    },
  ],
  [
    'unsafe workflow',
    (b) => {
      b.project.workflow = {
        reference_entry_id: entryId,
        candidate_entry_id: null,
        comparison_href: 'https://example.com/',
      };
      rehash(b);
    },
  ],
])
  void test(`delivery reader rejects ${String(name)}`, async () => {
    const bundle = fixture({ named: true });
    mutate(bundle);
    await assert.rejects(openResearchDelivery(JSON.stringify(bundle)));
  });
void test('delivery reader rejects excess input and honours cancellation before parsing', async () => {
  await assert.rejects(
    openResearchDelivery(' '.repeat(DELIVERY_INPUT_LIMIT + 1)),
    /上限/,
  );
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    openResearchDelivery(JSON.stringify(fixture()), controller.signal),
    { name: 'AbortError' },
  );
  await assert.rejects(openResearchDelivery('not JSON'), /JSON/);
});

function editorFixture() {
  const b = fixture(),
    record = b.records[0],
    file = b.files[1];
  record.kind = 'editor';
  record.summary = { protocol: 'electrode-editor/1' };
  const result = {
    schema: 'electrode-editor/1',
    status: 'completed',
    electrode_count: 2,
    evaluated_xyz_mm: [
      [1, 2, 3],
      [4, 5, 6],
    ],
    edited_metrics: {
      field_relative: 0.9,
      sensitivity_tail: 0.8,
      localization_relative: 0.7,
    },
  };
  file.content = JSON.stringify({
    schema: 'research-project-snapshot/1',
    kind: 'editor',
    record_id: recordId,
    payload: {
      record: { key: recordId },
      cache: {
        key: recordId,
        result,
        result_sha256: sha(JSON.stringify(result)),
      },
    },
  });
  return rehash(b);
}
void test('completed editor delivery binds both saved keys and the result checksum', async () => {
  const b = editorFixture();
  assert.equal(
    (await openResearchDelivery(JSON.stringify(b))).entries[0].entry.kind,
    'editor',
  );
  for (const mutate of [
    (s) => {
      s.payload.cache.result.status = 'failed';
      s.payload.cache.result_sha256 = sha(
        JSON.stringify(s.payload.cache.result),
      );
    },
    (s) => {
      s.payload.cache.key = 'd'.repeat(64);
    },
    (s) => {
      s.payload.record.key = 'd'.repeat(64);
    },
    (s) => {
      s.payload.cache.result_sha256 = 'd'.repeat(64);
    },
  ]) {
    const changed = structuredClone(b),
      snapshot = JSON.parse(changed.files[1].content);
    mutate(snapshot);
    changed.files[1].content = JSON.stringify(snapshot);
    rehash(changed);
    await assert.rejects(
      openResearchDelivery(JSON.stringify(changed)),
      /编辑结果/,
    );
  }
});
void test('uploaded metric and summary display values retain their original scalar types', async () => {
  for (const mutate of [
    (b) => {
      const s = JSON.parse(b.files[1].content);
      s.payload.record.metrics.reference_median_mm = {};
      b.files[1].content = JSON.stringify(s);
    },
    (b) => {
      b.records[0].summary.protocol = {};
    },
  ]) {
    const b = fixture();
    mutate(b);
    rehash(b);
    await assert.rejects(openResearchDelivery(JSON.stringify(b)));
  }
});
void test('a layout summary saying whether signal simulation accepts the layout opens, and only as a boolean', async () => {
  for (const simulation of [true, false]) {
    const b = fixture();
    b.records[0].summary = { ...b.records[0].summary, simulation };
    rehash(b);
    const opened = await openResearchDelivery(JSON.stringify(b));
    assert.equal(opened.project.entries[0].summary.simulation, simulation);
  }
  for (const simulation of ['true', 1, null]) {
    const b = fixture();
    b.records[0].summary = { ...b.records[0].summary, simulation };
    rehash(b);
    await assert.rejects(openResearchDelivery(JSON.stringify(b)));
  }
});

// Plan 0005 slice 4: a layout of 8 to 64 electrodes, with one name per point (the service's snapshot_name_count).
/** The named 64-electrode fixture cut to its first `points` electrodes and `names` names (both `points` by default). */
function kDelivery(points, names = points, { named = true } = {}) {
  const b = fixture({ named }),
    s = JSON.parse(b.files[1].content),
    layout = s.payload.record.layout;
  const extend = (rows, n, make) =>
    Array.from({ length: n }, (_, i) => rows[i] ?? make(i));
  layout.xyzMm = extend(layout.xyzMm, points, (i) => [i, -i, 90]);
  layout.regionIndices = extend(layout.regionIndices, points, (i) => i % 2);
  if (named)
    s.electrode_annotation.electrode_names = extend(
      s.electrode_annotation.electrode_names,
      names,
      (i) => `N${i + 1}`,
    );
  b.files[1].content = JSON.stringify(s);
  return rehash(b);
}
void test('delivery reader opens layouts of 8 to 64 electrodes with one name per point', async () => {
  for (const points of [8, 16, 63, 64]) {
    for (const named of [true, false]) {
      const b = kDelivery(points, points, { named }),
        opened = await openResearchDelivery(JSON.stringify(b));
      const snapshot = opened.entries[0].snapshot;
      assert.equal(snapshot.payload.record.layout.xyzMm.length, points);
      assert.equal(
        snapshot.electrode_annotation?.electrode_names.length,
        named ? points : undefined,
      );
      assert.equal(opened.entries[0].snapshot_json, b.files[1].content);
    }
  }
  // 64 points: the fixture itself, byte for byte.
  assert.equal(
    (await openResearchDelivery(JSON.stringify(fixture({ named: true }))))
      .entries[0].snapshot.electrode_annotation.electrode_names.length,
    64,
  );
});
void test('delivery reader refuses 7 and 65 electrodes and names that do not match the points', async () => {
  for (const [points, names, message] of [
    [7, 7, /交付布局坐标或指标无效/],
    [65, 65, /交付布局坐标或指标无效/],
    [7, 64, /交付布局坐标或指标无效/],
    [16, 64, /交付电极名称与记录不匹配/],
    [16, 15, /交付电极名称与记录不匹配/],
    [16, 17, /交付电极名称与记录不匹配/],
    [64, 16, /交付电极名称与记录不匹配/],
    [64, 63, /交付电极名称与记录不匹配/],
  ])
    await assert.rejects(
      openResearchDelivery(JSON.stringify(kDelivery(points, names))),
      message,
      `${points} points, ${names} names`,
    );
  for (const points of [7, 65])
    await assert.rejects(
      openResearchDelivery(JSON.stringify(kDelivery(points, points, { named: false }))),
      /交付布局坐标或指标无效/,
    );
  const b = kDelivery(16),
    s = JSON.parse(b.files[1].content);
  s.electrode_annotation.electrode_names[1] = s.electrode_annotation.electrode_names[0];
  b.files[1].content = JSON.stringify(s);
  await assert.rejects(openResearchDelivery(JSON.stringify(rehash(b))), /交付电极名称与记录不匹配/);
});

/** The delivery `b` in the versions of 1.0 (phase 4, slice 14): the delivery, its snapshots, their electrode names and
 * an editor result one version on, the snapshot texts changed only there. */
function atOneZero(b) {
  b.schema = 'eeg-research-delivery/2';
  for (const file of b.files.slice(1))
    file.content = file.content
      .replace('"research-project-snapshot/1"', '"research-project-snapshot/2"')
      .replace('"eeg-electrode-annotation/1"', '"eeg-electrode-annotation/2"');
  return rehash(b);
}
void test('delivery reader opens the versions 0.x wrote and those of 1.0, and no other', async () => {
  for (const options of [{}, { named: true }, { legacy: true }]) {
    const old = await openResearchDelivery(JSON.stringify(fixture(options)));
    assert.equal(old.project.schema, 'research-project/1');
    const b = atOneZero(fixture(options)),
      opened = await openResearchDelivery(JSON.stringify(b));
    assert.equal(opened.project.schema, 'research-project/2');
    assert.equal(JSON.parse(opened.entries[0].snapshot_json).schema, 'research-project-snapshot/2');
    assert.deepEqual(opened.entries[0].snapshot.payload, old.entries[0].snapshot.payload);
    if (options.named)
      assert.equal(opened.entries[0].snapshot.electrode_annotation.schema, 'eeg-electrode-annotation/2');
  }
  // A 0.x snapshot in a delivery of 1.0 (a project 1.0 continued) opens too.
  const mixed = fixture({ named: true });
  mixed.schema = 'eeg-research-delivery/2';
  assert.equal((await openResearchDelivery(JSON.stringify(rehash(mixed)))).project.schema, 'research-project/2');
  // An editor result of 1.0.
  const editor = editorFixture(), snapshot = JSON.parse(editor.files[1].content);
  snapshot.payload.cache.result.schema = 'electrode-editor/2';
  snapshot.payload.cache.result_sha256 = sha(JSON.stringify(snapshot.payload.cache.result));
  editor.files[1].content = JSON.stringify(snapshot);
  assert.equal((await openResearchDelivery(JSON.stringify(atOneZero(rehash(editor))))).entries[0].entry.kind, 'editor');
  // Versions never written.
  const unknown = fixture({ named: true });
  unknown.schema = 'eeg-research-delivery/3';
  await assert.rejects(openResearchDelivery(JSON.stringify(rehash(unknown))), /交付包格式无效/);
  for (const [from, to, message] of [
    ['"research-project-snapshot/1"', '"research-project-snapshot/3"', /交付快照与记录不匹配/],
    ['"eeg-electrode-annotation/1"', '"eeg-electrode-annotation/3"', /交付电极名称与记录不匹配/],
  ]) {
    const changed = fixture({ named: true });
    changed.files[1].content = changed.files[1].content.replace(from, to);
    await assert.rejects(openResearchDelivery(JSON.stringify(rehash(changed))), message);
  }
});

void test('delivery reader lazily parses entry snapshots in a single active slot and evicts deselected entries', async () => {
  const b = fixture(),
    secondId = '18358bf4-143e-4431-8456-b99328462b39',
    secondRecordId = 'c'.repeat(64);
  const s2 = JSON.parse(b.files[1].content);
  s2.record_id = secondRecordId;
  s2.payload.record.id = secondRecordId;
  const content2 = JSON.stringify(s2);
  b.records.push({
    ...b.records[0],
    id: secondId,
    record_id: secondRecordId,
    title: 'Second layout',
    path: `records/${secondId}.json`,
  });
  b.files.push({
    path: `records/${secondId}.json`,
    media_type: 'application/json',
    encoding: 'utf-8',
    size_bytes: Buffer.byteLength(content2),
    sha256: sha(content2),
    content: content2,
  });
  rehash(b);

  const opened = await openResearchDelivery(JSON.stringify(b));
  assert.equal(opened.entries.length, 2);
  const desc0 = Object.getOwnPropertyDescriptor(opened.entries[0], 'snapshot');
  const desc1 = Object.getOwnPropertyDescriptor(opened.entries[1], 'snapshot');
  assert.equal(typeof desc0?.get, 'function');
  assert.equal(typeof desc1?.get, 'function');
  assert.equal(desc0?.enumerable, true);

  // Repeated access on the active entry returns the same cached snapshot reference.
  const firstRead = opened.entries[0].snapshot;
  assert.equal(opened.entries[0].snapshot, firstRead);
  assert.equal(firstRead.record_id, recordId);

  // Selecting the second entry replaces the single active cache slot and evicts entry 0's object tree.
  const secondRead = opened.entries[1].snapshot;
  assert.equal(opened.entries[1].snapshot, secondRead);
  assert.equal(secondRead.record_id, secondRecordId);
  const rereadFirst = opened.entries[0].snapshot;
  assert.notEqual(rereadFirst, firstRead);
  assert.deepEqual(rereadFirst, firstRead);
});
