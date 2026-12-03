<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>
    <!-- 跨模块数据看板: 仅特定模块展示 -->
    <div v-if="meta.key === 'station_register'" class="dashboard-panel">
      <h3 class="dash-title">海洋监测数据看板</h3>
      <div class="cross-chain-grid">
        <article class="chain-card" v-for="(chain, idx) in stationChains" :key="idx">
          <strong class="chain-label">{{ chain.label }}</strong>
          <span class="chain-value">{{ chain.value }}</span>
          <span class="chain-detail">{{ chain.detail }}</span>
        </article>
      </div>
    </div>
    <!-- 赤潮预警面板 -->
    <div v-if="meta.key === 'red_tide_alert'" class="redtide-panel">
      <h3 class="dash-title">赤潮预警实时状态</h3>
      <div class="redtide-header-bar">
        <div class="risk-badge" :class="redTideRisk">
          <span>总体风险: <strong>{{ redTideRisk === 'high' ? '高' : redTideRisk === 'medium' ? '中' : '低' }}</strong></span>
        </div>
        <span>活跃预警: <strong>{{ redTideData?.active_count ?? 0 }}</strong> / 总数: <strong>{{ redTideData?.total_alerts ?? 0 }}</strong></span>
      </div>
      <div v-if="redTideData?.risk_areas?.length" class="redtide-list">
        <article v-for="(area, idx) in redTideData.risk_areas" :key="idx" class="redtide-card" :class="area.severity === '严重' ? 'severe' : 'warning'">
          <div class="rt-area">
            <strong>{{ area.area }}</strong>
            <span class="rt-severity">{{ area.severity }}</span>
          </div>
          <span>藻种: {{ area.species }} | 密度: {{ area.density }}</span>
          <span>面积: {{ area.area_km2 }} | 持续: {{ area.days }}天</span>
          <span>水质记录: {{ area.quality_records }} | 营养盐: {{ area.nutrient_records }}</span>
        </article>
      </div>
    </div>
    <!-- 站点地图面板 -->
    <div v-if="meta.key === 'station_register'" class="station-map-panel">
      <h3 class="dash-title">监测站点分布地图</h3>
      <div class="station-map-grid">
        <article v-for="station in stationMapData?.stations" :key="station.station_id" class="station-card" :class="station.status === '运行中' ? 'active' : station.status === '已建站' ? 'built' : 'pending'">
          <div class="station-card-head">
            <strong>{{ station.station_name }}</strong>
            <span class="station-status-tag">{{ station.status }}</span>
          </div>
          <span class="station-coords">{{ station.coords || '未设置坐标' }}</span>
          <span>{{ station.sea_area }} | {{ station.station_type }}</span>
          <div class="station-data-grid">
            <span>水质: {{ station.water_quality }}</span>
            <span>营养盐: {{ station.nutrient }}</span>
            <span>海流: {{ station.current }}</span>
            <span>海气: {{ station.meteo }}</span>
            <span>设备: {{ station.equipment }}</span>
            <span>浮游: {{ station.plankton }}</span>
            <span>底栖: {{ station.benthos }}</span>
            <span>沉积: {{ station.sediment }}</span>
          </div>
          <span class="data-complete">数据完备度: {{ station.data_completeness }}</span>
          <span v-if="station.red_tide_risk" class="red-tide-warn">赤潮风险</span>
        </article>
      </div>
    </div>
    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>
    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>
    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form><div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-if="meta.key === 'model_simulation'">验证详情</th>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块链接</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-if="meta.key === 'model_simulation'">
            <button class="link" type="button" :data-testid="`open-verification-${row.id}`" @click="verification.openPanel(row)">
              验证详情
            </button>
          </td>
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            {{ row.status }}
            <span v-if="meta.key === 'meteorological_obs' && row._wind_judgment" class="wind-tag" :class="windTagClass(row._wind_judgment)">
              {{ row._wind_judgment }}
            </span>
          </td>
          <td class="cross-links-cell"><span class="cross-link-tag" v-for="(link, lk) in extractCrossLinks(row)" :key="String(lk)">{{ link }}</span></td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3 + (meta.key === 'model_simulation' ? 1 : 0)" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>
    <!-- 模型验证详情面板：海风观测判定、整段/限定受理、重开、补采与追溯 -->
    <div v-if="meta.key === 'model_simulation' && verification.showPanel" class="modal-backdrop" data-testid="verification-panel">
      <section class="modal verification-modal">
        <header class="verification-head">
          <div>
            <h3>模型验证详情 · {{ verification.currentModel?.模拟主题 }}</h3>
            <p class="verification-sub">
              关联站点：{{ verification.currentModel?.关联站点 || '—' }} ｜
              原申请时窗：{{ verification.currentModel?.验证时窗开始 || '—' }} 至
              {{ verification.currentModel?.验证时窗结束 || '—' }} ｜
              当前状态：{{ verification.history?.current_status || verification.currentModel?.status }}
            </p>
          </div>
          <button class="btn ghost" type="button" @click="verification.closePanel()">关闭</button>
        </header>

        <p v-if="verification.panelError" class="error-text">{{ verification.panelError }}</p>
        <p v-if="verification.panelMessage" class="ok-text">{{ verification.panelMessage }}</p>

        <div v-if="verification.judgment" class="judgment-summary">
          <article class="judge-card"><strong>时窗分钟数</strong><span>{{ verification.judgment.total_minutes }}</span></article>
          <article class="judge-card calm"><strong>静风零值</strong><span>{{ verification.judgment.counts['静风零值'] }}</span></article>
          <article class="judge-card"><strong>有效观测</strong><span>{{ verification.judgment.counts['有效观测'] }}</span></article>
          <article class="judge-card gap"><strong>设备失联</strong><span>{{ verification.judgment.counts['设备失联'] }}</span></article>
          <article class="judge-card gap"><strong>待补采</strong><span>{{ verification.judgment.counts['待补采'] }}</span></article>
          <article class="judge-card" :class="verification.judgment.ready_for_full_verification ? 'calm' : 'gap'">
            <strong>整段验证</strong><span>{{ verification.judgment.ready_for_full_verification ? '可受理' : '受阻' }}</span>
          </article>
        </div>

        <div class="verification-actions">
          <button class="btn primary" type="button" data-testid="action-full" @click="verification.submitFull()">整段受理（原申请点送验）</button>
          <button class="btn" type="button" data-testid="action-limited" :disabled="!verification.judgment?.ready_for_limited_verification" @click="verification.submitLimited()">
            限定验证（航前判断）
          </button>
          <button class="btn" type="button" data-testid="action-reopen" @click="verification.submitReopen()">重开原验证</button>
          <button class="btn ghost" type="button" @click="verification.refresh()">刷新判定</button>
        </div>

        <div class="limited-range">
          <label><span>限定区段开始</span>
            <input v-model="verification.limitedStart" data-testid="limited-start" placeholder="YYYY-MM-DD HH:MM" />
          </label>
          <label><span>限定区段结束</span>
            <input v-model="verification.limitedEnd" data-testid="limited-end" placeholder="YYYY-MM-DD HH:MM" />
          </label>
        </div>

        <h4 class="section-title">逐分钟海风观测判定（仅采信同站资料）</h4>
        <div class="table-scroll compact">
          <table class="data-table">
            <thead>
              <tr><th>时刻</th><th>判定</th><th>来源</th><th>风速</th><th>核验状态</th><th>证据出处</th></tr>
            </thead>
            <tbody>
              <tr v-for="slot in verification.judgment.timeline" :key="slot.minute" :data-judgment="slot.judgment">
                <td>{{ slot.minute }}</td>
                <td><span class="wind-tag" :class="windTagClass(slot.judgment)">{{ slot.judgment }}</span></td>
                <td>{{ slot.source || '—' }}</td>
                <td>{{ slot.wind_speed || '—' }}</td>
                <td>{{ slot.verify_status || '—' }}</td>
                <td>{{ slot.evidence_note }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="verification.judgment.excluded_neighbor_records?.length" class="neighbor-box">
          <h4 class="section-title">邻站资料（已排除，不得混入本站核验）</h4>
          <ul>
            <li v-for="(item, idx) in verification.judgment.excluded_neighbor_records" :key="idx">
              {{ item.minute }} ｜ {{ item.station }} ｜ 风速 {{ item.wind_speed }} ｜ {{ item.reason }}
            </li>
          </ul>
        </div>

        <h4 class="section-title">接班组补采任务（不占用已有合格资料时刻）</h4>
        <p class="muted">共 {{ verification.supplement?.total ?? 0 }} 条，待办 {{ verification.supplement?.open ?? 0 }} 条</p>
        <div class="table-scroll compact">
          <table class="data-table">
            <thead>
              <tr><th>缺测时刻</th><th>异常原因</th><th>状态</th><th>班次</th><th>说明</th></tr>
            </thead>
            <tbody>
              <tr v-for="task in verification.supplement?.tasks ?? []" :key="task.id">
                <td>{{ task.target_minute }}</td>
                <td>{{ task.异常原因 }}</td>
                <td>{{ task.状态 }}</td>
                <td>{{ task.班次 }}</td>
                <td>{{ task.备注说明 }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <h4 class="section-title">验证历史与资料追溯</h4>
        <div class="history-list">
          <article v-for="record in verification.history?.verification_records ?? []" :key="record.id" class="history-card">
            <header>
              <strong>第{{ record.attempt_no }}次送验 · {{ record.受理方式 }}</strong>
              <span>{{ record.created_at }} ｜ {{ record.operator }}</span>
            </header>
            <p>结论：{{ record.outcome }} ｜ 合格 {{ record.usable_minutes }}/{{ record.total_minutes }} 分钟
              <template v-if="record.limited_start"> ｜ 限定区段 {{ record.limited_start }} 至 {{ record.limited_end }}</template>
            </p>
            <details>
              <summary>采用的同站人工/自动资料（{{ record.citations.length }} 条）</summary>
              <ul>
                <li v-for="cite in record.citations" :key="cite.meteo_id">
                  {{ cite.minute }} ｜ {{ cite.source }} ｜ 风速 {{ cite.wind_speed }} ｜ {{ cite.verify_status }} ｜ 核验人 {{ cite.verifier || '—' }}
                </li>
              </ul>
            </details>
            <details v-if="record.excluded_neighbor_records?.length">
              <summary>被排除的邻站资料（{{ record.excluded_neighbor_records.length }} 条）</summary>
              <ul>
                <li v-for="(item, idx) in record.excluded_neighbor_records" :key="idx">
                  {{ item.minute }} ｜ {{ item.station }} ｜ {{ item.reason }}
                </li>
              </ul>
            </details>
          </article>
        </div>

        <div v-if="verification.history?.offline_investigations?.length" class="offline-box">
          <h4 class="section-title">离线排查（与模型采用资料分开留存）</h4>
          <ul>
            <li v-for="item in verification.history.offline_investigations" :key="item.meteo_id">
              {{ item.minute }} ｜ {{ item.source }} ｜ {{ item.verify_status }} ｜ {{ item.note }}
            </li>
          </ul>
        </div>
      </section>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { useWorkbench } from '@/composables/useWorkbench'
import { useVerificationPanel } from '@/composables/useVerificationPanel'

const props = defineProps<{ moduleKey: string }>()

const {
  meta,
  rows,
  total,
  errorMessage,
  filters,
  filterFields,
  showCreate,
  creating,
  createValues,
  stationMapData,
  redTideData,
  redTideRisk,
  stats,
  stationChains,
  statusSummary,
  extractCrossLinks,
  resetFilters,
  exportRows,
  openCreate,
  submitCreate,
  runAction,
  reload,
} = useWorkbench(props.moduleKey)

const verification = useVerificationPanel(reload)

function windTagClass(judgment: string): string {
  if (judgment.includes('静风')) return 'wind-calm'
  if (judgment.includes('失联') || judgment.includes('待补采')) return 'wind-gap'
  return 'wind-valid'
}
</script>

<style scoped>
.dashboard-panel,
.redtide-panel,
.station-map-panel {
  background: linear-gradient(135deg, #e8f4fd 0%, #f0f8ff 100%);
  border: 1px solid #bdd7ee;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1a5276;
  border-bottom: 2px solid #3498db;
  padding-bottom: 6px;
}
.cross-chain-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}
.chain-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #3498db;
}
.chain-label {
  font-size: 13px;
  color: #555;
}
.chain-value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1a5276;
  margin: 4px 0;
}
.chain-detail {
  font-size: 11px;
  color: #888;
}
.redtide-header-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 10px;
  align-items: center;
}
.risk-badge {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
}
.risk-badge.high { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.risk-badge.medium { background: #fef5e7; color: #e67e22; border: 1px solid #f39c12; }
.risk-badge.low { background: #e8f8f0; color: #27ae60; border: 1px solid #2ecc71; }
.redtide-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}
.redtide-card {
  background: #fff;
  border-radius: 5px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.redtide-card.severe { border-left: 3px solid #e74c3c; }
.redtide-card.warning { border-left: 3px solid #f39c12; }
.rt-area { display: flex; justify-content: space-between; }
.rt-severity { font-size: 11px; padding: 1px 6px; border-radius: 3px; }
.severe .rt-severity { background: #fde8e8; color: #c0392b; }
.warning .rt-severity { background: #fef5e7; color: #e67e22; }
.station-map-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.station-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.station-card.active { border-left: 3px solid #27ae60; }
.station-card.built { border-left: 3px solid #3498db; }
.station-card.pending { border-left: 3px solid #95a5a6; }
.station-card-head { display: flex; justify-content: space-between; align-items: center; }
.station-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
}
.active .station-status-tag { background: #e8f8f0; color: #27ae60; }
.built .station-status-tag { background: #e8f4fd; color: #3498db; }
.pending .station-status-tag { background: #f5f5f5; color: #7f8c8d; }
.station-coords { color: #888; font-size: 11px; }
.station-data-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 2px 6px;
  font-size: 10px;
  color: #666;
}
.data-complete { color: #3498db; font-weight: 600; font-size: 11px; }
.red-tide-warn {
  background: #fde8e8;
  color: #c0392b;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 10px;
  display: inline-block;
  width: fit-content;
}
.cross-link-tag {
  display: inline-block;
  background: #e8f4fd;
  color: #2980b9;
  font-size: 10px;
  padding: 1px 5px;
  margin: 1px 2px;
  border-radius: 3px;
  white-space: nowrap;
}
.cross-links-cell {
  max-width: 180px;
  overflow: hidden;
}
.cross-links-cell .cross-link-tag {
  display: block;
  margin: 1px 0;
}
.wind-tag {
  display: inline-block;
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
  margin-left: 4px;
  white-space: nowrap;
}
.wind-calm { background: #e8f8f0; color: #1e8449; border: 1px solid #27ae60; }
.wind-valid { background: #e8f4fd; color: #2471a3; border: 1px solid #3498db; }
.wind-gap { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.verification-modal {
  width: min(980px, 100%);
  max-height: 92vh;
}
.verification-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}
.verification-sub {
  margin: 6px 0 0;
  font-size: 12px;
  color: #666;
}
.ok-text { color: #1e8449; font-size: 13px; }
.judgment-summary {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 8px;
  margin: 12px 0;
}
.judge-card {
  background: #f8fafc;
  border: 1px solid #d5dbdf;
  border-radius: 6px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #555;
}
.judge-card span { font-size: 18px; font-weight: 700; color: #1a5276; }
.judge-card.calm { border-left: 3px solid #27ae60; }
.judge-card.gap { border-left: 3px solid #e74c3c; }
.verification-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 10px 0;
}
.limited-range {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}
.limited-range label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #555;
}
.limited-range input {
  min-width: 180px;
  padding: 6px 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
}
.section-title {
  margin: 16px 0 8px;
  font-size: 14px;
  color: #1a5276;
  border-left: 3px solid #3498db;
  padding-left: 8px;
}
.table-scroll.compact {
  max-height: 280px;
  overflow: auto;
}
.table-scroll.compact .data-table {
  font-size: 12px;
}
.neighbor-box,
.offline-box {
  background: #fef5e7;
  border: 1px solid #f39c12;
  border-radius: 8px;
  padding: 10px 14px;
  margin: 10px 0;
  font-size: 12px;
}
.neighbor-box ul,
.offline-box ul {
  margin: 6px 0 0;
  padding-left: 18px;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.history-card {
  border: 1px solid #d5dbdf;
  border-radius: 8px;
  padding: 10px 14px;
  background: #fbfcfd;
  font-size: 12px;
}
.history-card header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  color: #1a5276;
  margin-bottom: 6px;
}
.history-card details {
  margin-top: 6px;
}
.history-card ul {
  margin: 6px 0 0;
  padding-left: 18px;
  max-height: 160px;
  overflow: auto;
}
.muted { color: #777; font-size: 12px; }
</style>