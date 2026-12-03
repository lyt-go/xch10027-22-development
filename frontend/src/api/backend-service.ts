import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

/** 海洋数据总览看板 */
export async function loadDashboard(): Promise<any> {
  const response = await request('/api/analysis/dashboard')
  if (!response.ok) throw new Error('数据看板读取失败')
  return await response.json()
}

/** 站点地图数据 */
export async function loadStationMap(): Promise<any> {
  const response = await request('/api/analysis/station-map')
  if (!response.ok) throw new Error('站点地图读取失败')
  return await response.json()
}

/** 赤潮预警面板 */
export async function loadRedTidePanel(): Promise<any> {
  const response = await request('/api/analysis/red-tide-panel')
  if (!response.ok) throw new Error('赤潮预警数据读取失败')
  return await response.json()
}

/** 跨模块数据链路查询 */
export async function loadCrossChain(endpoint: string, param: string): Promise<any> {
  const response = await request(`/api/analysis/chain/${endpoint}?${param}`)
  if (!response.ok) throw new Error('数据链路查询失败')
  return await response.json()
}

/** 设备与校准状态 */
export async function loadEquipmentStatus(): Promise<any> {
  const response = await request('/api/analysis/equipment-status')
  if (!response.ok) throw new Error('设备状态读取失败')
  return await response.json()
}

/** 栖息地总览 */
export async function loadHabitatOverview(): Promise<any> {
  const response = await request('/api/analysis/habitat-overview')
  if (!response.ok) throw new Error('栖息地数据读取失败')
  return await response.json()
}

// ── 模型验证：海风观测判定、整段/限定受理、重开、补采、历史追溯 ──

async function verificationPost(path: string, payload: Record<string, unknown> = {}): Promise<any> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(payload) })
  const body = await response.json()
  if (!response.ok) throw new Error(body.detail ?? '验证操作失败')
  return body
}

/** 验证接口：逐分钟海风观测判定（同站来源、零值出处、邻站排除） */
export async function loadWindJudgment(modelId: number): Promise<any> {
  const response = await request(`/api/verification/models/${modelId}/wind-judgment`)
  if (!response.ok) throw new Error('海风观测判定读取失败')
  return await response.json()
}

/** 整段受理原申请时窗；缺测则验证受阻并生成补采任务 */
export async function registerFullVerification(modelId: number, remark?: string): Promise<any> {
  return verificationPost(`/api/verification/models/${modelId}/full`, { remark })
}

/** 抽出有证据的连续区段做限定验证（航前判断） */
export async function registerLimitedVerification(
  modelId: number,
  start: string,
  end: string,
  remark?: string,
): Promise<any> {
  return verificationPost(`/api/verification/models/${modelId}/limited`, { start, end, remark })
}

/** 在原申请点重开验证，沿用原时窗与送验链路 */
export async function reopenVerification(modelId: number, remark?: string): Promise<any> {
  return verificationPost(`/api/verification/models/${modelId}/reopen`, { remark })
}

/** 补采任务：仅覆盖缺测/失联时刻 */
export async function loadSupplementTasks(modelId: number): Promise<any> {
  const response = await request(`/api/verification/models/${modelId}/supplement-tasks`)
  if (!response.ok) throw new Error('补采任务读取失败')
  return await response.json()
}

/** 历史追溯：人工/自动资料引用与离线排查分开留存 */
export async function loadVerificationHistory(modelId: number): Promise<any> {
  const response = await request(`/api/verification/models/${modelId}/history`)
  if (!response.ok) throw new Error('验证历史读取失败')
  return await response.json()
}