/** The head measurements the nearest-heads panel compares a subject with (plan 0005 slice 13; Python service only). */
import { ApiError, apiJson } from './task-client';
import { headMeasurementListing, type HeadMeasurementListing } from '../lib/nearest-heads.ts';

export type { HeadMeasurementListing, HeadMeasurements, MeasuredHead } from '../lib/nearest-heads.ts';

export const HEAD_MEASUREMENTS_UNREADABLE = '头模测量无法读取';

/** `GET /api/design-evaluation/head-measurements`, refused unless it is a `standard64-equator/1` listing. */
export async function readHeadMeasurements(signal?: AbortSignal): Promise<HeadMeasurementListing> {
  const data = await apiJson<unknown>('/api/design-evaluation/head-measurements', { signal, errorMessage: HEAD_MEASUREMENTS_UNREADABLE });
  const listing = headMeasurementListing(data);
  if (!listing) throw new ApiError(HEAD_MEASUREMENTS_UNREADABLE, 502);
  return listing;
}
