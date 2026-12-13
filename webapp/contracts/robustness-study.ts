import type {
  ElectrodeDesign,
  DesignResult,
  DesignTrial,
  NoiseModel,
} from '../lib/design-decision';
import type { CoordinateSourceMetadata } from './coordinate-source';

export type StudyProtocol = 'noise_seeds' | 'grid_displacements' | 'heads';
export type StudyStatus =
  | 'draft'
  | 'running'
  | 'paused_recovery'
  | 'paused_resource'
  | 'cancelling'
  | 'completed'
  | 'completed_with_failures'
  | 'cancelled';
export type StudyCaseStatus =
  | 'pending'
  | 'submitting'
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'failed_uncertain';
export type EmpiricalSummary = {
  n: number;
  median: number | null;
  p10: number | null;
  p90: number | null;
};
export type StudyRequest = {
  action: 'evaluate' | 'perturb';
  design: Omit<ElectrodeDesign, 'electrode_names' | 'source_metadata'>;
  radius_mm: number;
  seed: number;
  noise_model?: NoiseModel;
  conductivity_scenario?: string;
  head_id?: string;
  /** The layout's minimum spacing, 6, 8, 10 or 12 mm; absent at 4 mm (plan 0005 slice 9). */
  min_spacing_mm?: number;
};
export type StudyCaseSummary = {
  nominal: DesignResult['nominal'];
  trials: DesignTrial[];
  valid_trials: number;
  rejected_trials: number;
  trial_metrics: Record<string, EmpiricalSummary>;
};
export type StudyCase = {
  index: number;
  request: StudyRequest;
  key: string;
  status: StudyCaseStatus;
  receipt_id: string | null;
  annotation_id?: string;
  error: { code: string; message: string } | null;
  summary: StudyCaseSummary | null;
  source_sha256?: string;
  source_bytes?: number;
};
export type StudyAggregation = {
  protocol: StudyProtocol;
  case_count: number;
  completed_cases: number;
  failed_cases: number;
  cancelled_cases: number;
  pending_cases: number;
  quantile_method: 'type7_linear';
  interpretation: 'Ernie_within_model_empirical_cases' | 'cross_head_empirical_cases';
  groups: {
    radius_mm: number;
    case_count: number;
    completed_cases: number;
    failed_cases: number;
    nominal: Record<string, EmpiricalSummary>;
    trial_case_medians: Record<string, EmpiricalSummary>;
    trial_case_p10: Record<string, EmpiricalSummary>;
  }[];
};
/** The versions of a study and of its export that are read: 0.x wrote `/1`, 1.0 writes `/2` (phase 4, slice 14). */
export const STUDY_SCHEMAS = ['eeg-robustness-study/1', 'eeg-robustness-study/2'] as const;
export const STUDY_EXPORT_SCHEMAS = ['eeg-robustness-study-export/1', 'eeg-robustness-study-export/2'] as const;
export type RobustnessStudy = {
  cancel_requested?: boolean;
  schema: (typeof STUDY_SCHEMAS)[number];
  id: string;
  title: string;
  notes: string;
  protocol: StudyProtocol;
  status: StudyStatus;
  revision: number;
  created_at: string;
  updated_at: string;
  design: StudyRequest['design'];
  noise_model?: NoiseModel;
  conductivity_scenario?: string;
  /** The layout's minimum spacing for every case, 6, 8, 10 or 12 mm; absent at 4 mm (plan 0005 slice 9). */
  min_spacing_mm?: number;
  annotation: {
    electrode_names?: string[];
    source_metadata?: CoordinateSourceMetadata;
  };
  cases: StudyCase[];
  aggregation: StudyAggregation;
  last_error?: { code: string; message: string } | null;
};
export type StudyResponse = { study: RobustnessStudy };
export type StudyDirectoryEntry = Pick<
  RobustnessStudy,
  'id' | 'title' | 'protocol' | 'status' | 'created_at' | 'updated_at'
> & { case_count: number; completed_cases: number };
export type StudyExport = {
  schema: (typeof STUDY_EXPORT_SCHEMAS)[number];
  study: RobustnessStudy;
  cases: {
    index: number;
    key: string;
    source_sha256: string | null;
    cache: Record<string, unknown> | null;
    cache_json: string | null;
  }[];
};
