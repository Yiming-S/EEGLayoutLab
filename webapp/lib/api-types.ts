/**
 * Request types generated from the Python schemas (contracts/generated/openapi.d.ts; see contracts/README.md).
 * Build requests with these types instead of writing their shapes by hand, so that a change of a request
 * format fails type checking here instead of being rejected by the service at run time.
 */
import type { components } from '../../contracts/generated/openapi';

type Schemas = components['schemas'];

export type DesignEvaluationRequest = Schemas['DesignEvaluationRequest'];
/** The body of POST /api/design-evaluation/jobs: a bare request or a design-submission/1 envelope. */
export type DesignEvaluationBody = Schemas['DesignEvaluationBody'];
/** The body of POST /api/local-compute/jobs and /lookup (a radius search), in its canonical form. */
export type RadiusSearchRequest = Schemas['RadiusSearchRequest'];
/**
 * The body of POST /api/local-compute/jobs with a run option (batch 3): the request plus `time_limit_seconds`, 30 to 900,
 * left out for the default 135. The option enters neither the request nor its key; /lookup never takes it.
 */
export type RadiusSearchSubmission = Schemas['RadiusSearchSubmission'];
/** The body of POST /api/electrode-editor/jobs: a preparation or an evaluation of the parent's 8 to 64 stable slots. */
export type ElectrodeEditorRequest = Schemas['ElectrodeEditorRequest'];
/** The body of POST /api/source-reception/jobs and /lookup: a v1 request (no mode) or a v2 request of one mode. */
export type SourceReceptionRequest = Schemas['SourceReceptionRequest'];
/** The body of POST /api/robustness-studies: one design in 1 to 12 explicit cases of one protocol. */
export type RobustnessStudyInput = Schemas['RobustnessStudyInput'];
/** The body of POST /api/radius-sweeps and /preview: the axes of a sweep of radius searches, their shared settings and the runs' time limit. */
export type RadiusSweepInput = Schemas['RadiusSweepInput'];
/** The body of POST /api/projects: a new research project. */
export type ProjectCreate = Schemas['ProjectCreate'];
/** The body of PATCH /api/projects/<id>: the project's texts or comparison settings at its current revision. */
export type ProjectPatch = Schemas['ProjectPatch'];
/** The body of POST /api/projects/<id>/entries: a saved layout, named evaluation, electrode edit or signal result. */
export type ProjectEntryInput = Schemas['ProjectEntryInput'];
/** The body of PATCH /api/projects/<id>/entries/<entry>: an entry's title or notes at the current revision. */
export type ProjectEntryPatch = Schemas['ProjectEntryPatch'];
/** The body of DELETE /api/projects/<id>/entries/<entry> when no If-Match header names the revision. */
export type ProjectEntryDelete = Schemas['ProjectEntryDelete'];
// The coordinate-source types are in webapp/contracts/coordinate-source.ts, next to their validator.

export type PerturbationRadius = DesignEvaluationRequest['radius_mm'];
export type ConductivityScenarioId = NonNullable<DesignEvaluationRequest['conductivity_scenario']>;
export type DataPriorRequest = NonNullable<DesignEvaluationRequest['data_prior']>;

/**
 * `provenance.head_search` of a radius search on another head (plan 0005 slice 15, `head-radius-search/1`): the Ernie
 * candidates mapped onto the head, what was kept and why the others were dropped, the share kept per site of the request,
 * and two scalars of the layout on the head. The layout itself stays in Ernie coordinates (decision C1); no head
 * coordinate, path or personal label is in it.
 */
export type HeadSearchRegion = { site: string; ernie_candidates: number; kept_candidates: number; share: number };
export type HeadSearchProvenance = {
  schema: 'head-radius-search/1';
  head: { head_id: string; table_id?: string; protocol?: string } & Record<string, unknown>;
  spacing_mm: number;
  share_floor: number;
  candidates: {
    ernie_allowed: number; kept: number; kept_sha256?: string;
    dropped: { projection_over_10mm: number; head_inadmissible: number; outside_table: number; spacing_cover: number };
    spacing_conflict_pairs: number;
  };
  /** The request's sites in request order. */
  regions: HeadSearchRegion[];
  layout_on_head: { minimum_spacing_mm: number; maximum_projection_mm: number };
};
