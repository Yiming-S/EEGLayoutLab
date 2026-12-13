# Schema parity

Checks that every request format in `eeglayoutlab.schemas.registry` gives exactly the outcome of the Node
normalizer it replaces ([design 0001](../../docs/design/0001-local-first-architecture.md), decision 4):
the same parse result, the same acceptance and the same canonical bytes.

- `formats.json.gz` holds what the Node host's normalizers answered: 10,342 variants of 11 request formats, each
  with the text or bytes of the request, whether Node parsed and accepted it, the canonical text or the message of
  the refusal, and Node's lists of allowed values. It was recorded in slice 1 of
  [the phase 4 plan](../../docs/design/0001-phase-4-plan.md) from one module per format (`formats/<name>.mjs`, each
  with Node's own normalizer and the variants), which left the repository with the host in slice 2; the tag
  `node-host-freeze` has the host. The file cannot be made again here, and the tests read it.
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

A request format that the Node host never had has no recorded outcome to compare with: its schema is tested by
Python tests of its own. The recorded corpus stays as it is.

1. Define the schema in `src/eeglayoutlab/schemas/` with the JavaScript rules of `jsjson` and `types`, and an
   explicit canonical form.
2. Add it to `REQUEST_FORMATS` in `registry.py`.
3. Test each rule at and around its bounds, number spellings, UTF-16 strings, missing and extra keys.

A change to one of the 11 recorded formats that makes the service answer a recorded variant differently is a
departure from Node: it is listed in `divergences.json` with the slice and the reason, as before.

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

The recorded corpus is not extended: the host that would answer a new variant is gone. New behaviour is tested
by the schema's own Python tests, and a recorded variant whose outcome it changes gets its entry in the list.

Optimization batch 3 also departs from Node in four cache identity rules, not in any request format
(`NODE_DEPARTURES` in `tests/service/key_parity_support.py`): the interpreter fingerprint enters keys on macOS too,
the radius code identity hashes what the radius worker imports rather than every top-level `src/compact_eeg/*.py`,
the design identity also hashes the six core modules its worker imports, and the electrode editor's `parent_digest`
is the digest of the parent's layout rather than of the whole record. Phase 4 adds six: the workers are modules
(`workers-as-modules`); an identity names its code in one member, the import closure of its worker by module name
(`code-as-closure`), its data by package content (`data-as-packages`) and its runtime by platform and distribution,
with no absolute path (`runtime-by-distribution`); records are in the data directory and name one another by kind
and key (`records-in-the-data-directory`); and every identity names its version in `schema`, at 1.0's version,
without the members the other rules emptied (`identities-at-1.0`). The tests that compare with Node run under Node's
rules (the `node_identity_rules` fixture, listed in `NODE_COMPARISONS` in `tests/conftest.py`), which also put back
0.x's versions of the result and record formats that 1.0 moved to their next version (`versions_of_0x`,
`NODE_FORMAT_VERSIONS`); that move is no departure, since 1.0 reads both versions. Python-only tests pin the new
rules, `tests/service/test_key_matrix.py` checks what changes a key of 1.0 and what does not, and
`tests/test_worker_closure.py` keeps the manifest of the closures equal to the workers' imports.

## Running

From the repository root, with `pip install -e '.[dev,service]'`:

```sh
python -m pytest tests/test_schema_parity.py tests/test_schema_service.py tests/service -q
```
