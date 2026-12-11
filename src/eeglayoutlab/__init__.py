"""EEGLayoutLab application package: request schemas and the local service (docs/design/0001-local-first-architecture.md).

The science moves in from ``compact_eeg`` in phase 4 (design 0003, section 6): what computes from arrays is in
``eeglayoutlab.core`` since slice 6, the rest follows in slice 7.
"""

API_VERSION = '1'
"""Sent as ``X-EEG-API-Version`` and recorded in the OpenAPI document, as by the Node host."""
