"""EEGLayoutLab application package: request schemas and the local service (docs/design/0001-local-first-architecture.md).

The distribution is ``eeglayoutlab`` from 0.4.0 (``compact-eeg`` until then). The science, the package ``compact_eeg``
until 0.4.0 (design 0003, section 6), is here too: what computes from arrays in ``core``, forward-field data and the
solver in ``forward``, file primitives and formats in ``adapters``, the use cases in ``workflows``, and the worker
processes in ``workers``.
"""

API_VERSION = '1'
"""Sent as ``X-EEG-API-Version`` and recorded in the OpenAPI document, as by the Node host."""
