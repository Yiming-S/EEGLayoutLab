"""Every request format, defined once (design 0001, decision 4).

A format validates the value ``JSON.parse`` gives (``jsjson.parse``) and returns the value that Node's
normalizer returns, to be written with ``jsjson.stringify``. The service, the OpenAPI document and the
parity tests (``tests/schema_parity``) all read this table, so a format is added here and nowhere else.

``SERVICE_FORMATS`` holds the formats the Python service alone has (plan 0005 slice 11: the radius sweep; batch 3: the
radius-search submission with the run's time limit), which have no Node normalizer to compare with: the OpenAPI
document and the diagnostic endpoints read them too, the parity tests do not (their ``node`` is ``''``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Callable, Mapping

from pydantic import TypeAdapter

from . import (coordinate_source, electrode_editor, options, projects, radius_search, radius_sweep,
               robustness_study, source_reception, study_options, submission)


@dataclass(frozen=True)
class RequestFormat:
    name: str
    """URL segment and parity corpus key, for example ``design-evaluation``."""
    schema_name: str
    """Name of the body schema in the OpenAPI document and the generated TypeScript types."""
    body: Any
    """The validated type: a model or an annotated union."""
    canonical: Callable[[Any], dict[str, Any]]
    """Canonical value of a validated body, in Node's key order."""
    node: str
    """The Node code this format reproduces until the Node host is retired; ``''`` for a Python-only format."""
    options: Mapping[str, tuple[Any, ...]] = field(default_factory=dict)
    """Lists of allowed values that have a Node counterpart; the parity tests compare the two."""

    @cached_property
    def adapter(self) -> TypeAdapter:
        return TypeAdapter(self.body)

    def normalize(self, value: Any) -> dict[str, Any]:
        """Validate a parsed body and return its canonical value; raises ``ValueError`` when Node would reject it."""
        return self.canonical(self.adapter.validate_python(value))


REQUEST_FORMATS: dict[str, RequestFormat] = {
    format.name: format
    for format in (
        RequestFormat(
            name='coordinate-source',
            schema_name='CoordinateSource',
            body=coordinate_source.CoordinateSource,
            canonical=coordinate_source.canonical,
            node='validateCoordinateSource (webapp/contracts/coordinate-source.mjs)',
            options={
                'mni_coordinate_systems': coordinate_source.MNI_COORDINATE_SYSTEMS,
                'montage_formats': coordinate_source.MONTAGE_FORMATS,
            },
        ),
        RequestFormat(
            name='design-evaluation',
            schema_name='DesignEvaluationBody',
            body=submission.DesignEvaluationBody,
            canonical=submission.canonical_submission,
            node='designSubmission + normalizeDesignRequest (webapp/server/annotations/electrode-names.mjs, '
                 'webapp/server/design-evaluation-server.mjs)',
            options={
                'conductivity_scenarios': options.CONDUCTIVITY_SCENARIOS,
                'spatial_noise_lengths_mm': options.SPATIAL_NOISE_LENGTHS_MM,
                'data_prior_lengths_mm': options.DATA_PRIOR_LENGTHS_MM,
            },
        ),
        RequestFormat(
            name='electrode-editor',
            schema_name='ElectrodeEditorRequest',
            body=electrode_editor.ElectrodeEditorRequest,
            canonical=electrode_editor.canonical,
            node='normalizeEditorRequest (webapp/server/electrode-editor-server.mjs)',
        ),
        RequestFormat(
            name='project-create',
            schema_name='ProjectCreate',
            body=projects.ProjectCreateBody,
            canonical=projects.canonical,
            node='body + ProjectStore.create (webapp/server/projects/service.mjs, store.mjs)',
        ),
        RequestFormat(
            name='project-entry',
            schema_name='ProjectEntryInput',
            body=projects.ProjectEntryInput,
            canonical=projects.canonical,
            node='body + attachment + ProjectStore.attach (webapp/server/projects/service.mjs, store.mjs)',
            options={'entry_kinds': projects.ENTRY_KINDS},
        ),
        RequestFormat(
            name='project-entry-delete',
            schema_name='ProjectEntryDelete',
            body=projects.ProjectEntryDeleteBody,
            canonical=projects.canonical,
            node='body + ProjectStore.detach (webapp/server/projects/service.mjs, store.mjs)',
        ),
        RequestFormat(
            name='project-entry-patch',
            schema_name='ProjectEntryPatch',
            body=projects.ProjectEntryPatchBody,
            canonical=projects.canonical,
            node='body + ProjectStore.patchEntry (webapp/server/projects/service.mjs, store.mjs)',
        ),
        RequestFormat(
            name='project-patch',
            schema_name='ProjectPatch',
            body=projects.ProjectPatchBody,
            canonical=projects.canonical,
            node='body + ProjectStore.patch (webapp/server/projects/service.mjs, store.mjs)',
        ),
        RequestFormat(
            name='radius-search',
            schema_name='RadiusSearchRequest',
            body=radius_search.RadiusSearchRequest,
            canonical=radius_search.canonical,
            node='normalizeRequest (webapp/server/local-compute-server.mjs)',
            options={
                'mask_codes': radius_search.MASK_CODES,
                'spatial_noise_lengths_mm': options.SPATIAL_NOISE_LENGTHS_MM,
                'data_prior_lengths_mm': options.DATA_PRIOR_LENGTHS_MM,
                'electrode_counts': radius_search.ELECTRODE_COUNTS,
            },
        ),
        RequestFormat(
            name='robustness-study',
            schema_name='RobustnessStudyInput',
            body=robustness_study.RobustnessStudyInput,
            canonical=robustness_study.canonical,
            node='normalizeStudyInput (webapp/server/studies/protocol.mjs)',
            options={
                'protocols': study_options.STUDY_PROTOCOLS,
                'study_statuses': study_options.STUDY_STATUSES,
                'case_statuses': study_options.CASE_STATUSES,
                'nominal_metrics': study_options.NOMINAL_METRICS,
                'trial_metrics': study_options.TRIAL_METRICS,
            },
        ),
        RequestFormat(
            name='source-reception',
            schema_name='SourceReceptionRequest',
            body=source_reception.SourceReceptionRequest,
            canonical=source_reception.canonical,
            node='normalizeReceptionRequest, with normalizeSourceRequest for requests without mode '
                 '(webapp/contracts/source-reception.mjs)',
            options={'source_regions': source_reception.SOURCE_REGIONS},
        ),
    )
}


# Python-only formats (no Node counterpart), kept out of REQUEST_FORMATS and so out of the parity tests.
SERVICE_FORMATS: dict[str, RequestFormat] = {
    format.name: format
    for format in (
        RequestFormat(
            name='radius-submission',
            schema_name='RadiusSearchSubmission',
            body=radius_search.RadiusSearchSubmission,
            canonical=radius_search.canonical_submission,
            node='',
        ),
        RequestFormat(
            name='radius-sweep',
            schema_name='RadiusSweepInput',
            body=radius_sweep.RadiusSweepInput,
            canonical=radius_sweep.canonical,
            node='',
        ),
    )
}
