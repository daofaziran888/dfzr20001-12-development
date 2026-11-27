<template>
  <section class="page wok-page">
    <header class="page-head">
      <div>
        <h2>锅班接手 · 杀青交料验收</h2>
        <p class="page-desc">
          萎凋只给凭签工位送料；代理权限归属实际锅位与班次，不跨锅位共享。
          实物受理返回受理号后才生成杀青草稿，双方当面签清才能转手，凭受理号恢复办结，每袋茶只投料扣减一次。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reloadAll">刷新全部</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
    <p v-if="successMessage" class="success-text">{{ successMessage }}</p>

    <!-- 1. 锅位与资格 -->
    <section class="wok-section">
      <h3>① 锅位与验收代理资格（按锅位/班次归属）</h3>
      <table class="data-table">
        <thead>
          <tr><th>锅位编号</th><th>锅位名称</th><th>状态</th><th>本班次资格人员</th></tr>
        </thead>
        <tbody>
          <tr v-for="s in stations" :key="s.id">
            <td>{{ s.锅位编号 }}</td>
            <td>{{ s.锅位名称 }}</td>
            <td>{{ s.状态 }}</td>
            <td>
              <span v-for="q in qualsByStation(s.锅位编号)" :key="q.id" class="qual-chip">
                {{ q.班次 }} · {{ q.人员 }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 2. 签发锅班接手签 -->
    <section class="wok-section">
      <h3>② 签发锅班接手签</h3>
      <form class="inline-form" @submit.prevent="submitTicket">
        <label>锅位
          <select v-model="ticketForm.锅位编号" required>
            <option value="" disabled>选择锅位</option>
            <option v-for="s in stations" :key="s.id" :value="s.锅位编号">{{ s.锅位编号 }}</option>
          </select>
        </label>
        <label>班次
          <input v-model="ticketForm.班次" placeholder="如 甲班" required />
        </label>
        <label>持签人员
          <input v-model="ticketForm.持签人员" placeholder="须具备本锅位本班次资格" required />
        </label>
        <label>萎凋记录ID
          <input v-model.number="ticketForm.萎凋记录ID" type="number" placeholder="送料的萎凋袋" required />
        </label>
        <button class="btn primary" type="submit">签发接手签</button>
      </form>
      <table class="data-table">
        <thead>
          <tr><th>接手签号</th><th>锅位</th><th>班次</th><th>持签人</th><th>现持签人</th><th>萎凋ID</th><th>状态</th></tr>
        </thead>
        <tbody>
          <tr v-for="t in tickets" :key="t.id">
            <td>{{ t.接手签号 }}</td>
            <td>{{ t.锅位编号 }}</td>
            <td>{{ t.班次 }}</td>
            <td>{{ t.持签人员 }}</td>
            <td>{{ t.现持签人 }}</td>
            <td>{{ t.萎凋记录ID ?? '—' }}</td>
            <td><span class="status-pill" :class="t.状态">{{ t.状态 }}</span></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 3. 实物接手（受理）-->
    <section class="wok-section">
      <h3>③ 实物接手（凭签受理，返回受理号，投料记录暂不写入）</h3>
      <form class="inline-form" @submit.prevent="submitAccept">
        <label>接手签号
          <input v-model="acceptForm.接手签号" required />
        </label>
        <label>验收人员
          <input v-model="acceptForm.验收人员" required />
        </label>
        <label>请求号（幂等）
          <input v-model="acceptForm.request_id" placeholder="可选，重复提交不重复受理" />
        </label>
        <button class="btn primary" type="submit">接过实物并受理</button>
      </form>
      <table class="data-table">
        <thead>
          <tr>
            <th>受理号/接手号</th><th>锅位</th><th>班次</th><th>验收身份</th>
            <th>当前持签人</th><th>萎凋ID</th><th>杀青草稿</th><th>杀青记录</th><th>状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="i in intakes" :key="i.id">
            <td>{{ i.受理号 }}<br /><small>#{{ i.接手号 }}</small></td>
            <td>{{ i.锅位编号 }}</td>
            <td>{{ i.班次 }}</td>
            <td>{{ i.验收人员 }}</td>
            <td>{{ i.当前持签人 }}</td>
            <td>{{ i.萎凋记录ID }}</td>
            <td>#{{ i.杀青草稿ID }}</td>
            <td>{{ i.投料记录ID ? `#${i.投料记录ID}` : '未写入' }}</td>
            <td><span class="status-pill" :class="i.状态">{{ i.状态 }}</span></td>
            <td>
              <button v-if="i.状态 !== '已办结'" class="link" type="button" @click="openTransfer(i)">
                签清转手
              </button>
              <button v-if="i.状态 !== '已办结'" class="link" type="button" @click="openResume(i)">
                恢复办结
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 4. 受理号回查 -->
    <section class="wok-section">
      <h3>④ 受理号回查：继续办结 / 已有接续人 / 已办结</h3>
      <form class="inline-form" @submit.prevent="queryRequest">
        <label>受理号
          <input v-model="queryNo" placeholder="如 JSS-0001" required />
        </label>
        <button class="btn" type="submit">回查</button>
      </form>
      <div v-if="requestDetail" class="detail-box">
        <p>
          结论：<strong :class="`concl-${requestDetail.结论}`">{{ requestDetail.结论 }}</strong>
          ｜状态：{{ requestDetail.状态 }}｜锅位：{{ requestDetail.锅位编号 }}（{{ requestDetail.班次 }}）
        </p>
        <p>
          当时验收身份：{{ requestDetail.验收人员 }} ｜当前持签人：{{ requestDetail.当前持签人 }}
          ｜杀青草稿：#{{ requestDetail.杀青草稿ID }}
          ｜杀青记录：{{ requestDetail.投料记录ID ? `#${requestDetail.投料记录ID}` : '未写入' }}
        </p>
        <p v-if="requestDetail.转手记录.length">
          转手登记：
          <span v-for="r in requestDetail.转手记录" :key="r.id" class="qual-chip">
            {{ r.转手号 }}：{{ r.移交人 }} → {{ r.接交人 }}（双方已签认）
          </span>
        </p>
        <p v-if="requestDetail.投料台账">
          投料台账：{{ requestDetail.投料台账.投料号 }}，扣减 {{ requestDetail.投料台账.投料扣减 }}，
          经手人 {{ requestDetail.投料台账.投料人员 }}
        </p>
      </div>
    </section>

    <!-- 5. 萎凋送料清单 -->
    <section class="wok-section">
      <h3>⑤ 萎凋送料清单（只投料、只扣减一次）</h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>萎凋ID</th><th>登记编号</th><th>批次号</th><th>工序状态</th>
            <th>投料状态</th><th>受理号</th><th>投料号</th><th>投料人员</th><th>扣减</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="f in feedRows" :key="f.萎凋记录ID">
            <td>{{ f.萎凋记录ID }}</td>
            <td>{{ f.登记编号 }}</td>
            <td>{{ f.批次号 || '—' }}</td>
            <td>{{ f.status }}</td>
            <td><span class="status-pill" :class="f.投料状态">{{ f.投料状态 }}</span></td>
            <td>{{ f.投料受理号 || '—' }}</td>
            <td>{{ f.投料号 || '—' }}</td>
            <td>{{ f.投料人员 || '—' }}</td>
            <td>{{ f.投料扣减 || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 转手登记弹窗 -->
    <div v-if="transferTarget" class="modal-backdrop" @click.self="transferTarget = null">
      <form class="modal" @submit.prevent="submitTransfer">
        <h3>当面签清转手 · {{ transferTarget.受理号 }}</h3>
        <p class="page-desc">只有现场双方签认才允许办理实物转手；双方都须具备锅位 {{ transferTarget.锅位编号 }} 资格。</p>
        <label class="create-field"><span>移交人（当前持签人：{{ transferTarget.当前持签人 }}）</span>
          <input v-model="transferForm.移交人" required />
        </label>
        <label class="create-field"><span>移交人签认</span>
          <input v-model="transferForm.移交人签认" placeholder="现场签名" required />
        </label>
        <label class="create-field"><span>接交人</span>
          <input v-model="transferForm.接交人" required />
        </label>
        <label class="create-field"><span>接交人签认</span>
          <input v-model="transferForm.接交人签认" placeholder="现场签名" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="transferTarget = null">取消</button>
          <button class="btn primary" type="submit">签清登记转手</button>
        </div>
      </form>
    </div>

    <!-- 恢复办结弹窗 -->
    <div v-if="resumeTarget" class="modal-backdrop" @click.self="resumeTarget = null">
      <form class="modal" @submit.prevent="submitResume">
        <h3>恢复受理请求 · {{ resumeTarget.受理号 }}</h3>
        <p class="page-desc">
          从原草稿直接记录杀青不被承认；由当前持签人（{{ resumeTarget.当前持签人 }}）
          凭受理号恢复那笔尚未写入的已受理请求，实际投料只成功一次。
        </p>
        <label class="create-field"><span>办结经手人</span>
          <input v-model="resumeForm.经手人" required />
        </label>
        <label class="create-field"><span>锅温设定（℃）</span>
          <input v-model="resumeForm.锅温设定" />
        </label>
        <label class="create-field"><span>杀青时长</span>
          <input v-model="resumeForm.杀青时长" />
        </label>
        <label class="create-field"><span>投叶量</span>
          <input v-model="resumeForm.投叶量" />
        </label>
        <label class="create-field"><span>失重率（%）</span>
          <input v-model="resumeForm.失重率" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="resumeTarget = null">取消</button>
          <button class="btn primary" type="submit">恢复并记录杀青</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  acceptMaterial,
  getFeedList,
  getRequestStatus,
  issueTicket,
  listIntakes,
  listQualifications,
  listStations,
  listTickets,
  resumeRequest,
  transferMaterial,
  type FeedRow,
  type HandoverTicket,
  type MaterialIntake,
  type Qualification,
  type RequestStatus,
  type WokStation,
} from '@/api/wok-client'

const stations = ref<WokStation[]>([])
const qualifications = ref<Qualification[]>([])
const tickets = ref<HandoverTicket[]>([])
const intakes = ref<MaterialIntake[]>([])
const feedRows = ref<FeedRow[]>([])
const errorMessage = ref('')
const successMessage = ref('')

const ticketForm = ref({ 锅位编号: '', 班次: '', 持签人员: '', 萎凋记录ID: '' as number | '' })
const acceptForm = ref({ 接手签号: '', 验收人员: '', request_id: '' })

const queryNo = ref('')
const requestDetail = ref<RequestStatus | null>(null)

const transferTarget = ref<MaterialIntake | null>(null)
const transferForm = ref({ 移交人: '', 接交人: '', 移交人签认: '', 接交人签认: '' })

const resumeTarget = ref<MaterialIntake | null>(null)
const resumeForm = ref({ 经手人: '', 锅温设定: '', 杀青时长: '', 投叶量: '', 失重率: '' })

function flash(message: string, ok: boolean) {
  if (ok) {
    successMessage.value = message
    errorMessage.value = ''
  } else {
    errorMessage.value = message
    successMessage.value = ''
  }
}

function qualsByStation(stationNo: string): Qualification[] {
  return qualifications.value.filter((q) => q.锅位编号 === stationNo && q.资格状态 === '有效')
}

async function reloadAll() {
  try {
    const [s, q, t, i, f] = await Promise.all([
      listStations(),
      listQualifications(),
      listTickets(),
      listIntakes(),
      getFeedList(),
    ])
    stations.value = s
    qualifications.value = q
    tickets.value = t
    intakes.value = i
    feedRows.value = f
  } catch (error) {
    flash(error instanceof Error ? error.message : '数据加载失败', false)
  }
}

async function submitTicket() {
  const result = await issueTicket({
    锅位编号: ticketForm.value.锅位编号,
    班次: ticketForm.value.班次,
    持签人员: ticketForm.value.持签人员,
    萎凋记录ID: ticketForm.value.萎凋记录ID,
  })
  flash(result.message, result.ok)
  if (result.ok) await reloadAll()
}

async function submitAccept() {
  const result = await acceptMaterial(
    { 接手签号: acceptForm.value.接手签号, 验收人员: acceptForm.value.验收人员 },
    acceptForm.value.request_id,
  )
  flash(result.message, result.ok)
  if (result.ok) {
    acceptForm.value = { 接手签号: '', 验收人员: '', request_id: '' }
    await reloadAll()
  }
}

function openTransfer(intake: MaterialIntake) {
  transferTarget.value = intake
  transferForm.value = {
    移交人: intake.当前持签人,
    接交人: '',
    移交人签认: '',
    接交人签认: '',
  }
}

async function submitTransfer() {
  if (!transferTarget.value) return
  const result = await transferMaterial(transferTarget.value.id, { ...transferForm.value })
  flash(result.message, result.ok)
  if (result.ok) {
    transferTarget.value = null
    await reloadAll()
  }
}

function openResume(intake: MaterialIntake) {
  resumeTarget.value = intake
  resumeForm.value = { 经手人: intake.当前持签人, 锅温设定: '', 杀青时长: '', 投叶量: '', 失重率: '' }
}

async function submitResume() {
  if (!resumeTarget.value) return
  const values: Record<string, string> = {}
  for (const [key, value] of Object.entries(resumeForm.value)) {
    if (key !== '经手人' && value) values[key] = value
  }
  const result = await resumeRequest(
    resumeTarget.value.受理号,
    resumeForm.value.经手人,
    values,
  )
  flash(result.message, result.ok)
  if (result.ok) {
    resumeTarget.value = null
    await reloadAll()
  }
}

async function queryRequest() {
  try {
    const result = await getRequestStatus(queryNo.value.trim())
    requestDetail.value = result.detail
    flash('', true)
  } catch (error) {
    requestDetail.value = null
    flash(error instanceof Error ? error.message : '回查失败', false)
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.wok-section {
  margin-bottom: 22px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e4e9f0;
  border-radius: 8px;
}
.wok-section h3 {
  margin: 0 0 10px;
  font-size: 15px;
  color: #2c3e50;
}
.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
  margin-bottom: 12px;
}
.inline-form label {
  display: flex;
  flex-direction: column;
  font-size: 12px;
  color: #5d6d7e;
  gap: 4px;
}
.inline-form input,
.inline-form select {
  min-width: 150px;
  padding: 6px 8px;
  border: 1px solid #cfd8e3;
  border-radius: 4px;
}
.qual-chip {
  display: inline-block;
  margin: 2px 4px 2px 0;
  padding: 2px 8px;
  background: #eef4ff;
  border: 1px solid #b9d2f5;
  border-radius: 12px;
  font-size: 11px;
}
.status-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 11px;
}
.status-pill.待办结,
.status-pill.待接手 { background: #fff3cd; color: #856404; }
.status-pill.已转手,
.status-pill.已流转,
.status-pill.已接手 { background: #cce5ff; color: #004085; }
.status-pill.已办结,
.status-pill.已投料 { background: #d4edda; color: #155724; }
.status-pill.未投料 { background: #eceff3; color: #5d6d7e; }
.detail-box {
  padding: 10px 14px;
  background: #f8fafc;
  border-left: 3px solid #3498db;
  border-radius: 4px;
  font-size: 13px;
}
.concl-继续办结 { color: #856404; }
.concl-已有接续人 { color: #004085; }
.concl-已办结 { color: #155724; }
.success-text {
  color: #155724;
  background: #d4edda;
  padding: 8px 12px;
  border-radius: 4px;
}
</style>
