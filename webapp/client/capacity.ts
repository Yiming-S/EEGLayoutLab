/** The capacity check before a radius search at a spacing other than 4 mm (plan 0005 slice 9). */
import { ApiError, apiJson, sessionToken } from './task-client.ts';
import { capacityState, requestKey, type CapacityState, type ComputeRequest } from '../lib/local-compute.ts';

/**
 * Ask the service how many electrodes each region of `request` holds at its spacing: `POST /api/local-compute/capacity`
 * with the lookup's body. A 404 (a service without the route) is no table; a 400 is the request's own refusal.
 */
export async function readCapacity(request: ComputeRequest, signal?: AbortSignal, token?: string): Promise<CapacityState> {
  try {
    const answer = await apiJson<unknown>('/api/local-compute/capacity', {
      method: 'POST', signal, token: token ?? await sessionToken(signal), headers: { 'Content-Type': 'application/json' }, body: requestKey(request),
      errorMessage: '无法读取容量表',
    });
    return capacityState(answer);
  } catch (reason) {
    if (signal?.aborted) throw reason;
    if (reason instanceof ApiError && reason.status === 404) return { phase: 'unavailable' };
    return { phase: 'error', message: reason instanceof Error && reason.message ? reason.message : '无法读取容量表' };
  }
}
