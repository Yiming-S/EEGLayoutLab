# Schema parity

Checks that every request format in `eeglayoutlab.schemas.registry` gives exactly the outcome of the Node
normalizer it replaces ([design 0001](../../docs/design/0001-local-first-architecture.md), decision 4):
the same parse result, the same acceptance and the same canonical bytes.

- `formats.json.gz` records what the Node host's normalizers answer: `generate.mjs --formats` imports one module
  per format from `formats/` and runs Node's own normalizer over that module's variants;
  `python tests/schema_parity/record_formats.py` writes the file, and the tests read it, so they do not run the
  host. While the host is in the repository a test generates the corpus again and compares (phase 4 plan, slice 1).
- `generate.mjs --reference` writes the reference corpora of `reference.mjs`, generated at each test session; they
  need Node and nothing of the host:
  - `numbers`, `hypot`, `precision` and `round2`: JavaScript number spelling, `Math.hypot`, `toPrecision(4)` and
    `Math.round` on sampled doubles;
  - `keyorder`: `[text, JSON.stringify(JSON.parse(text))]` pairs, whose keys mix array indices (`"0"` to
    `"4294967294"`, which V8 writes first in ascending order) and ordinary keys (`"01"`, `"-1"`, `"1.5"`,
    non-ASCII digits, duplicates, a digit key longer than Python's 4300-digit `int()` limit), fixed and random,
    and texts nested 2,000 and 3,000 levels deep;
  - `paths`: `path.posix` `join`, `dirname`, `resolve`, `relative` and `normalize` on generated paths with dot
    segments, repeated and trailing slashes, absolute parts, empty strings and a leading `//`. `resolve` gets
    an absolute cwd as its first argument; `relative` resolves relative arguments against the recorded `cwd`.
- `tests/test_schema_parity.py` compares the Python schemas with the corpus; `tests/test_schema_service.py`
  sends the same bodies through the FastAPI service and checks the transport rules.
- `tests/service/test_jsjson_order.py` checks `jsjson.stringify` against `keyorder`, and
  `tests/service/test_nodepath.py` checks `eeglayoutlab.jobs.nodepath` against `paths`. The design-evaluation
  variants accepted here are also the requests of the key parity test ([tests/service](../service/README.md)).
- The tests skip without Pydantic, FastAPI, httpx or Node, so the native runtime suite runs unchanged.
  With `EEG_REQUIRE_SCHEMA_PARITY=1`, as in CI, a missing dependency fails the run instead.

## Adding a format

1. Define the schema in `src/eeglayoutlab/schemas/` with the JavaScript rules of `jsjson` and `types`, and an
   explicit canonical form in Node's key order.
2. Add it to `REQUEST_FORMATS` in `registry.py`.
3. Add `formats/<name>.mjs` exporting `name`, `normalize` (the Node functions, unchanged) and `variants`, and
   name it in `FORMAT_MODULES` of `generate.mjs`; then record the corpus again (`python tests/schema_parity/record_formats.py`). Cover each rule at and around its bounds, number spellings, UTF-16 strings,
   missing and extra keys, and random combinations. The shared fixtures alone miss most rule errors. Build the
   variants for a list of allowed values from Node's list, and export the lists as `options` so that
   `test_option_lists_match_node` compares them with the Python schema. A normalizer that throws a
   `TypeError`, `RangeError` or `ReferenceError` (a 500 in the host) stops generation. `normalize` may return a
   promise, which `generate.mjs` awaits (the project formats run Node's asynchronous store checks).
4. Regenerate the OpenAPI document and the TypeScript types (see [contracts](../../contracts/README.md)).

## Deliberate departures from Node

The Node host is frozen at the `node-host-freeze` tag, and plan
[0005](../../docs/design/0005-k-channel-workflow-plan.md) adds behaviour that it does not have (decision K2).
Node stays the reference for every request it accepts today. A variant whose Python outcome departs from Node's on
purpose is listed in `divergences.json`, with the slice that introduced it, the reason, Node's outcome (parsed,
accepted, SHA-256 of the canonical text) and Python's (parsed, accepted, canonical text):

- `tests/test_schema_parity.py` and `tests/test_schema_service.py` expect Python's recorded outcome for a listed
  variant and Node's for every other;
- `test_divergences_still_describe_node` fails when a listed variant is gone or Node now answers otherwise;
- the Node-driven comparisons (`tests/service/key_parity_support.py`, `tests/service/test_annotations.py`) skip
  listed variants, which have no Node answer to match.

The Node code itself is not extended. New variants for new behaviour go into `formats/*.mjs` together with their
entry in the list.

Optimization batch 3 also departs from Node in four cache identity rules, not in any request format
(`NODE_DEPARTURES` in `tests/service/key_parity_support.py`): the interpreter fingerprint enters keys on macOS too,
the radius code identity hashes the worker's modules (`RADIUS_WORKER_CODE`, and `RADIUS_PRIOR_CODE` with a data
prior) rather than every top-level `src/compact_eeg/*.py`, the design identity also hashes the six core modules its
worker imports, and the electrode editor's `parent_digest` is the digest of the parent's layout rather than of the
whole record. The tests that compare with Node run under Node's rules (the `node_identity_rules` fixture, listed in
`NODE_COMPARISONS` in `tests/conftest.py`); Python-only tests pin the new rules, and `tests/test_code_closure.py`
keeps each code list equal to its worker's imports.

## Running

From the repository root, with `pip install -e '.[dev,service]'`:

```sh
python -m pytest tests/test_schema_parity.py tests/test_schema_service.py tests/service -q
```
