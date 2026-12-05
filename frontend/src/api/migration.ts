/** 标准效期迁移中心的接口封装（主前缀 /api/standard-migration）。 */
import { request } from './client'

const PREFIX = '/api/standard-migration'

export type Json = Record<string, any>

async function migGet<T>(path: string): Promise<T> {
  const response = await request(`${PREFIX}${path}`)
  return (await response.json()) as T
}

async function migPost<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(`${PREFIX}${path}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return (await response.json()) as T
}

function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const migrationApi = {
  scenario: () => migGet<Json>('/scenario'),
  resetScenario: () => migPost<Json>('/scenario/reset'),
  orders: () => migGet<Json>('/orders'),
  orderDetail: (ref: string | number) => migGet<Json>(`/orders/${ref}`),
  switchOrder: (ref: string | number, to: 'new' | 'legacy', actor?: string) =>
    migPost<Json>(`/orders/${ref}/switch`, { to, actor }),
  rollbackOrder: (ref: string | number, payload: Record<string, unknown> = {}) =>
    migPost<Json>(`/orders/${ref}/rollback`, payload),
  verify: (params: { training_id?: number | string; date?: string; order_no?: string }) =>
    migGet<Json>(`/verify${query(params)}`),
  receipts: (params: Record<string, string | number> = {}) =>
    migGet<Json>(`/receipts${query(params)}`),
  receipt: (receiptNo: string) => migGet<Json>(`/receipts/${encodeURIComponent(receiptNo)}`),
  events: (orderNo?: string) => migGet<Json>(`/events${query({ order_no: orderNo })}`),
  materials: () => migGet<Json>('/repeal-materials'),
  confirmMaterial: (id: number, confirmer: string, note?: string) =>
    migPost<Json>(`/repeal-materials/${id}/confirm`, { confirmer, note }),
  recover: (orderNo?: string) => migGet<Json>(`/evidence/recover${query({ order_no: orderNo })}`),
  ingestScore: (payload: Record<string, unknown>) => migPost<Json>('/scores/ingest', payload),
  retrains: () => migGet<Json>('/retrains'),
  legacyStandards: (asOf?: string) => migGet<Json>(`/legacy-standards${query({ as_of: asOf })}`),
  arrangeRetrain: (trainingId: number, payload: Record<string, unknown> = {}) =>
    migPost<Json>('/sessions/retrain', { training_id: trainingId, ...payload }),
}
