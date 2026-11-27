/** 锅班接手 API：接手签、实物受理、当面转手、恢复办结、送料清单。 */
import { fetchJson, request } from './client'

const API = '/api/wok'

export type WokStation = {
  id: number
  锅位编号: string
  锅位名称: string
  状态: string
}

export type Qualification = {
  id: number
  锅位编号: string
  班次: string
  人员: string
  资格状态: string
}

export type HandoverTicket = {
  id: number
  接手签号: string
  锅位编号: string
  班次: string
  持签人员: string
  现持签人: string
  萎凋记录ID: number | null
  批次号: string
  状态: string
}

export type MaterialIntake = {
  id: number
  接手号: number
  受理号: string
  接手签号: string
  萎凋记录ID: number
  批次号: string
  锅位编号: string
  班次: string
  验收人员: string
  当前持签人: string
  状态: string
  杀青草稿ID: number
  投料记录ID: number | null
  办结人员: string
}

export type TransferLedger = {
  id: number
  转手号: string
  受理号: string
  锅位编号: string
  移交人: string
  接交人: string
  移交人签认: string
  接交人签认: string
}

export type FeedRow = {
  萎凋记录ID: number
  登记编号: string
  批次号: string
  负责人: string
  status: string
  投料状态: string
  投料受理号: string
  投料扣减: string | number
  投料人员: string
  投料号: string
}

export type RequestStatus = {
  受理号: string
  接手号: number
  状态: string
  结论: string
  验收人员: string
  当前持签人: string
  锅位编号: string
  班次: string
  萎凋记录ID: number
  杀青草稿ID: number
  投料记录ID: number | null
  转手记录: TransferLedger[]
  投料台账: FeedRow | null
}

type ListResult<T> = { ok: boolean; items: T[] }
type MutationResult = { ok: boolean; message: string; entry?: Record<string, any> }

async function readMutation(response: Response): Promise<MutationResult> {
  const payload = await response.json().catch(() => ({}))
  if (response.ok) return payload as MutationResult
  // FastAPI 业务拒绝返回 {detail: "..."}，归一化成统一 message
  const detail = (payload as { detail?: unknown }).detail
  const message = typeof detail === 'string'
    ? detail
    : `操作被拒绝（HTTP ${response.status}）`
  return { ok: false, message }
}

export async function listStations(): Promise<WokStation[]> {
  return (await fetchJson<ListResult<WokStation>>(`${API}/stations`)).items
}

export async function listQualifications(): Promise<Qualification[]> {
  return (await fetchJson<ListResult<Qualification>>(`${API}/qualifications`)).items
}

export async function listTickets(): Promise<HandoverTicket[]> {
  return (await fetchJson<ListResult<HandoverTicket>>(`${API}/tickets`)).items
}

export async function issueTicket(values: Record<string, any>): Promise<MutationResult> {
  const response = await request(`${API}/tickets`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return readMutation(response)
}

export async function listIntakes(): Promise<MaterialIntake[]> {
  return (await fetchJson<ListResult<MaterialIntake>>(`${API}/intakes`)).items
}

export async function acceptMaterial(
  values: Record<string, any>,
  requestId = '',
): Promise<MutationResult> {
  const response = await request(`${API}/intakes`, {
    method: 'POST',
    body: JSON.stringify({ values, request_id: requestId }),
  })
  return readMutation(response)
}

export async function listTransfers(): Promise<TransferLedger[]> {
  return (await fetchJson<ListResult<TransferLedger>>(`${API}/transfers`)).items
}

export async function transferMaterial(
  intakeId: number,
  values: Record<string, string>,
): Promise<MutationResult> {
  const response = await request(`${API}/intakes/${intakeId}/transfer`, {
    method: 'POST',
    body: JSON.stringify(values),
  })
  return readMutation(response)
}

export async function resumeRequest(
  requestNo: string,
  operator: string,
  values: Record<string, any> = {},
  requestId = '',
): Promise<MutationResult> {
  const response = await request(`${API}/requests/${requestNo}/resume`, {
    method: 'POST',
    body: JSON.stringify({ 经手人: operator, values, request_id: requestId }),
  })
  return readMutation(response)
}

export async function getRequestStatus(requestNo: string): Promise<{ ok: boolean; detail: RequestStatus }> {
  const response = await request(`${API}/requests/${requestNo}`)
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(typeof payload.detail === 'string' ? payload.detail : '受理号回查失败')
  }
  return response.json()
}

export async function getFeedList(): Promise<FeedRow[]> {
  return (await fetchJson<ListResult<FeedRow>>(`${API}/feed-list`)).items
}
