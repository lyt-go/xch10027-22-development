import { reactive, ref } from 'vue'

import {
  loadWindJudgment,
  registerFullVerification,
  registerLimitedVerification,
  reopenVerification,
  loadSupplementTasks,
  loadVerificationHistory,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

/**
 * 模型详情页验证面板：
 * 从验证接口查询海风观测判定，发起整段受理/限定验证/重开，
 * 并查看补采任务与历史资料追溯。返回 reactive 对象，模板可直接解包 ref。
 */
export function useVerificationPanel(reloadTable: () => Promise<void>) {
  const showPanel = ref(false)
  const currentModel = ref<EntryRow | null>(null)
  const judgment = ref<any>(null)
  const supplement = ref<any>(null)
  const history = ref<any>(null)
  const limitedStart = ref('')
  const limitedEnd = ref('')
  const panelMessage = ref('')
  const panelError = ref('')
  const loading = ref(false)

  async function safeRun(fn: () => Promise<any>) {
    panelError.value = ''
    panelMessage.value = ''
    try {
      const result = await fn()
      if (result?.message) panelMessage.value = result.message
      await refresh()
      await reloadTable()
      return result
    } catch (error) {
      panelError.value = error instanceof Error ? error.message : '验证操作失败'
      return null
    }
  }

  async function openPanel(row: EntryRow) {
    currentModel.value = row
    showPanel.value = true
    panelError.value = ''
    panelMessage.value = ''
    await refresh()
  }

  function closePanel() {
    showPanel.value = false
    currentModel.value = null
    judgment.value = null
    supplement.value = null
    history.value = null
  }

  async function refresh() {
    if (!currentModel.value) return
    const modelId = Number(currentModel.value.id)
    loading.value = true
    try {
      const [judge, tasks, hist] = await Promise.all([
        loadWindJudgment(modelId),
        loadSupplementTasks(modelId),
        loadVerificationHistory(modelId),
      ])
      judgment.value = judge
      supplement.value = tasks
      history.value = hist
      const firstRange = judge.evidenced_ranges?.[0]
      if (firstRange) {
        limitedStart.value = firstRange.start
        limitedEnd.value = firstRange.end
      }
      if (currentModel.value) {
        const fresh = { ...currentModel.value, status: hist.current_status }
        currentModel.value = fresh
      }
    } catch (error) {
      panelError.value = error instanceof Error ? error.message : '验证面板加载失败'
    } finally {
      loading.value = false
    }
  }

  function submitFull() {
    if (!currentModel.value) return
    return safeRun(() => registerFullVerification(Number(currentModel.value!.id), '工作台整段受理'))
  }

  function submitLimited() {
    if (!currentModel.value) return
    if (!limitedStart.value || !limitedEnd.value) {
      panelError.value = '请填写限定验证区段的开始与结束时刻'
      return Promise.resolve(null)
    }
    return safeRun(() =>
      registerLimitedVerification(
        Number(currentModel.value!.id),
        limitedStart.value,
        limitedEnd.value,
        '航前判断限定验证',
      ),
    )
  }

  function submitReopen() {
    if (!currentModel.value) return
    return safeRun(() => reopenVerification(Number(currentModel.value!.id), '收到失联迟报后重开原验证'))
  }

  return reactive({
    showPanel,
    currentModel,
    judgment,
    supplement,
    history,
    limitedStart,
    limitedEnd,
    panelMessage,
    panelError,
    loading,
    openPanel,
    closePanel,
    refresh,
    submitFull,
    submitLimited,
    submitReopen,
  })
}
