# Shared data contracts

Versioned wire definitions and test fixtures belong here. They do not import the
web framework, Three.js, the Node server, or Python workflows.

`layout.ts` defines browser-safe layout types. The current request formats and
their compatibility rules are documented in [API formats](api-formats.md).
The executable fixtures in [requests.json](fixtures/requests.json) are consumed
by `tests/test_api_contracts.py` (and, until the Node host left in phase 4, by its `check-api-contracts.mjs`).

[plugin-options.json](fixtures/plugin-options.json) holds plugin declarations and
option inputs, written by hand, with what the check gives each: the canonical text,
or a reason code and where ([design 0006](../docs/design/0006-plugin-api.md), section 4).
The Python canonicalizer writes the expectations
(`python -m eeglayoutlab.adapters.extensions.options --write`; `--check` compares).
`tests/plugins/test_options_corpus.py` holds Python to the file, and
`webapp/scripts/check-plugin-options.mjs` holds `webapp/lib/plugin-options.ts` to it.

[plugin-records](fixtures/plugin-records) holds synthetic `design-evaluation/3` records
(a noise plugin, two metric plugins, both together), each the `cache.json` of a saved
evaluation, formed with the host's own identity and declaration code so their digests
check ([API formats](api-formats.md), "Plugin records"). No plugin is installed to read them.
Those at the top are 0.5's, whose plugins declared `>=0.1.0,<0.2.0`, kept byte for byte so that
1.0.0 is seen to read them; `1.0/` holds the same records as plugins of 1.0.0 declare them.
`python tests/service/plugin_records_support.py --write` writes them (`--check` compares);
`tests/service/test_plugin_records.py` and `webapp/scripts/check-extension-records.mjs` read them.

The existing service and Python validators remain authoritative. Request
fixtures assert the HTTP normalizer's exact canonical JSON and the Python
validator's result for that canonical request. These can intentionally differ:
the radius worker adds an empty `mask_codes` array for a free-domain request,
while the HTTP representation omits it.

## Generated request types

The Python package defines the request formats in one place,
`eeglayoutlab.schemas` ([design 0001](../docs/design/0001-local-first-architecture.md),
decision 4). The tests in [`tests/schema_parity`](../tests/schema_parity/README.md)
compare the registered formats with the legacy Node normalizers on generated variants
and shared fixtures. The [divergence list](../tests/schema_parity/divergences.json)
records the requests that intentionally behave differently in Python. For shared requests,
the radius search (`radius-search`), the electrode
editor (`electrode-editor`), the signal simulation (`source-reception`, v1 and v2
told apart by whether `mode` is present), the robustness study (`robustness-study`) and the
five research-project bodies (`project-create`, `project-patch`, `project-entry`,
`project-entry-patch` and `project-entry-delete`) also reproduce Node's rejection messages
(`eeglayoutlab.schemas.radius_search.normalize_request`,
`eeglayoutlab.schemas.electrode_editor.normalize_editor_request`,
`eeglayoutlab.schemas.source_reception.normalize_reception_request`,
`eeglayoutlab.jobs.studies.normalize_study_input` and the `normalize_*` functions of
`eeglayoutlab.schemas.projects`, which also give Node's status: 409 for a layout entry
whose `annotation_id` is not a string but converts to a digest, else 400).
The frozen Node host provides the reference for requests that both hosts support.

[`generated/openapi.json`](generated/openapi.json) is written from those schemas, and
[`generated/openapi.d.ts`](generated/openapi.d.ts) from that document. Do not edit
either file. After changing a schema, regenerate both from the repository root:

```sh
python -m eeglayoutlab.server.openapi contracts/generated/openapi.json
cd webapp && npm run generate:api-types
```

`tests/test_schema_service.py` and `webapp/scripts/check-api-types.mjs` fail while
either file is out of date. The interface imports the request types through
`webapp/lib/api-types.ts`, and the coordinate-source types through
`webapp/contracts/coordinate-source.ts`.

The document describes the canonical form of each request, which the interface
sends. The service also accepts the spellings Node accepts for a default value
(`''` for `conductivity_scenario` and `head_id`, `false` or `''` for `robustness`,
any value for `design.name`, where a non-string means the default name; in a radius
search, `null` or `{"kind": "iid"}` for `noise_model`, `null` for `data_prior` and
an empty `mask_codes` in a free mode), so a request can be valid for the service
without being valid for the document.

## Changing a format

To change a wire format, state its compatibility/version policy and update the
shared valid and invalid examples. Keep scientific input and result checks at
their existing boundaries. Numerical protocol changes require separate
scientific identity and regression review.
