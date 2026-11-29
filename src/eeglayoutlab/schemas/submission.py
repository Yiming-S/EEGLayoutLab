"""``design-submission/1`` envelope (webapp/server/annotations/electrode-names.mjs).

The interface wraps a design-evaluation request with presentation metadata:
electrode names and, optionally, the coordinate source of an imported layout.
Neither enters the request or its cache key. There is one name per point of the
design: 64 as in Node, or 8 to 63 for a K-point design (plan 0005 slice 3).
"""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Discriminator, Field, Tag, model_validator

from . import coordinate_source
from .coordinate_source import JS_TRIM, CoordinateSource, utf16_length
from .design_evaluation import ELECTRODES, MIN_ELECTRODES, DesignEvaluationRequest

__all__ = ['DesignEvaluationBody', 'DesignSubmission', 'ElectrodeName', 'ElectrodeNames', 'ElectrodeNames64',
           'canonical_submission', 'names_message', 'JS_TRIM']


def names_message(count: int) -> str:
    """The refusal of a name list for a design of ``count`` points (Node's text, ``electrodeNames``, at 64)."""
    return f'需要{count}个不重复的电极名称，每个名称最多128个字符且不含控制字符。'


def _electrode_name(value: str) -> str:
    if all(c in JS_TRIM for c in value) or utf16_length(value) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('electrode names are non-blank, at most 128 UTF-16 units and free of control characters')
    return value


def _distinct(names: list[str]) -> list[str]:
    if len(set(names)) != len(names):
        raise ValueError('electrode names must be distinct')
    return names


# Length is checked in UTF-16 units by _electrode_name. Pydantic's own min/max_length would also convert the
# value to a Rust string, rejecting lone surrogates that Node accepts; the bounds are kept for the schema only.
ElectrodeName = Annotated[str, Field(strict=True, json_schema_extra={'minLength': 1, 'maxLength': 128}), AfterValidator(_electrode_name)]
def _names(minimum: int, maximum: int) -> Any:
    return Annotated[list[ElectrodeName], Field(min_length=minimum, max_length=maximum,
                                                json_schema_extra={'uniqueItems': True}),
                     AfterValidator(_distinct)]


# One name per point: 8 to 64 (the envelope checks that the count is the design's).
ElectrodeNames = _names(MIN_ELECTRODES, ELECTRODES)
# Robustness studies stay 64-point designs until plan 0005 slice 6.
ElectrodeNames64 = _names(ELECTRODES, ELECTRODES)


class DesignSubmission(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_: Literal['design-submission/1'] = Field(alias='schema')
    request: DesignEvaluationRequest
    electrode_names: ElectrodeNames
    # Optional but not nullable: Node checks any value that is present, null included, with validateCoordinateSource.
    # The default is not validated, so None here means absent; it is left out of the schema so the field stays non-nullable.
    source_metadata: CoordinateSource = Field(default=None, json_schema_extra=lambda schema: schema.pop('default', None))

    @model_validator(mode='after')
    def _one_name_per_point(self) -> DesignSubmission:
        count = self.request.design.electrode_count
        if len(self.electrode_names) != count:
            raise ValueError(names_message(count))
        return self

    def canonical(self) -> dict[str, Any]:
        out: dict[str, Any] = {'request': self.request.canonical(), 'electrode_names': list(self.electrode_names)}
        if self.source_metadata is not None:
            out['source_metadata'] = coordinate_source.canonical(self.source_metadata)
        return out


def _kind(value: Any) -> str:
    # Node treats anything whose schema is not exactly 'design-submission/1' as a bare request.
    if isinstance(value, dict):
        return 'submission' if value.get('schema') == 'design-submission/1' else 'request'
    return 'submission' if isinstance(value, DesignSubmission) else 'request'


DesignEvaluationBody = Annotated[
    Union[Annotated[DesignEvaluationRequest, Tag('request')], Annotated[DesignSubmission, Tag('submission')]],
    Discriminator(_kind),
]


def canonical_submission(body: DesignEvaluationRequest | DesignSubmission) -> dict[str, Any]:
    """What Node's ``designSubmission`` + ``normalizeDesignRequest`` keep: the request and, if sent, the names and
    the coordinate source, in that order."""
    return body.canonical() if isinstance(body, DesignSubmission) else {'request': body.canonical()}
