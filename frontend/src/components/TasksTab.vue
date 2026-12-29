<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  CheckCircle2,
  Compass,
  GitFork,
  Lock,
  Navigation,
  Send,
  ShieldAlert,
  UserPlus,
  Users
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import {
  ALERT_LEVEL_META,
  formatDateTimeCompact,
  formatMeters,
  formatReason
} from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()
const feedbackDrafts = ref<Record<number, string>>({})
const runningDemoTaskId = ref<number | null>(null)

const activeAlert = computed(() => store.activeAlert)
const isWorker = computed(() => store.currentRole === 'worker')
const canRequestAssist = computed(() => Boolean(store.permissions.can_request_assist))

const hasOpenTaskForAlert = computed(() => {
  if (!activeAlert.value) return false
  return store.tasks.some((t) => t.alert_id === activeAlert.value!.alert_id && !t.end_time)
})

function isCurrentUserAssignee(assigneeId: number | null): boolean {
  return assigneeId !== null && assigneeId === store.currentUserId
}

function canAccept(task: {
  assignee_id: number | null
  end_time: string | null
  is_candidate?: boolean
  candidate_ids?: number[]
}): boolean {
  if (!isWorker.value || task.end_time || task.assignee_id !== null) return false
  if (typeof task.is_candidate === 'boolean') return task.is_candidate
  if (Array.isArray(task.candidate_ids)) return task.candidate_ids.includes(store.currentUserId)
  return true
}

async function runConcurrentDemo(taskId: number) {
  runningDemoTaskId.value = taskId
  try {
    await store.runConcurrentAcceptDemo(taskId)
  } finally {
    runningDemoTaskId.value = null
  }
}

async function sendFeedback(taskId: number) {
  const text = (feedbackDrafts.value[taskId] ?? '').trim()
  if (!text) return
  await store.submitTaskFeedback(taskId, text)
  feedbackDrafts.value[taskId] = ''
}
</script>

<template>
  <div class="space-y-4">
    <!-- Family/Elder Manual Assist Trigger -->
    <section
      v-if="activeAlert && canRequestAssist && !hasOpenTaskForAlert"
      class="rounded-3xl border border-zju-200 bg-gradient-to-br from-zju-50 to-white p-4 text-xs shadow-apple-sm"
    >
      <div class="flex items-start justify-between gap-3">
        <div>
          <p class="text-sm font-bold text-zju-950">存在待派单告警 #{{ activeAlert.alert_id }}</p>
          <p class="mt-1 text-[11px] leading-relaxed text-pg-ink-muted">
            按 GiST 空间索引筛选所在社区最近 2 名值班网格员并发送协助邀请。
          </p>
        </div>
        <AppleButton
          variant="primary"
          size="sm"
          @click="store.requestAssist(activeAlert.alert_id)"
        >
          <UserPlus class="h-3.5 w-3.5" aria-hidden="true" />
          <span>发起协助</span>
        </AppleButton>
      </div>
    </section>

    <!-- Worker Privacy Boundary Notice -->
    <section
      v-if="isWorker"
      class="flex items-start gap-2.5 rounded-2xl border border-zju-100 bg-zju-50/70 p-3 text-[11px] text-zju-950"
    >
      <Lock class="mt-0.5 h-4 w-4 shrink-0 text-zju-800" aria-hidden="true" />
      <p class="leading-relaxed">
        网格员隐私边界：接单前仅见社区与告警等级；接单后解锁最新位置与最近步道参考点，结单后权限立即收回，历史轨迹始终不可见。
      </p>
    </section>

    <!-- Concurrent Accept Demo Result Card -->
    <section
      v-if="store.concurrentDemoResult"
      class="apple-card border-zju-200 p-4 text-xs"
      aria-label="受邀人并发抢单验证结果"
    >
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 font-bold text-pg-ink">
          <GitFork class="h-4 w-4 text-zju-800" aria-hidden="true" />
          <span>并发抢单验证 · 任务 #{{ store.concurrentDemoResult.task_id }}</span>
        </div>
        <StatusPill
          v-if="store.concurrentDemoResult.winner_name || store.concurrentDemoResult.winner_id"
          tone="safe"
        >
          胜出：{{ store.concurrentDemoResult.winner_name || `账号 ${store.concurrentDemoResult.winner_id}` }}
        </StatusPill>
      </div>
      <p v-if="store.concurrentDemoResult.summary" class="mt-1.5 text-[11px] text-pg-ink-muted">
        {{ store.concurrentDemoResult.summary }}
      </p>
      <div class="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div
          v-for="r in store.concurrentDemoResult.results"
          :key="r.user_id"
          class="rounded-2xl border p-2.5 text-[11px]"
          :class="
            r.accepted || r.success
              ? 'border-emerald-200 bg-emerald-50/80 text-emerald-950'
              : 'border-amber-200 bg-amber-50/80 text-amber-950'
          "
        >
          <div class="flex items-center justify-between gap-1 font-bold">
            <span>{{ r.name || `网格员 ${r.user_id}` }}</span>
            <span class="font-mono text-[10px]">
              {{ r.status_code ?? (r.accepted || r.success ? 200 : 409) }}
            </span>
          </div>
          <p class="mt-1 leading-snug opacity-90">
            {{ r.message || r.detail || (r.accepted || r.success ? '接单成功' : '并发冲突，任务已被接单') }}
          </p>
        </div>
      </div>
    </section>

    <!-- Tasks List -->
    <section class="space-y-2.5">
      <div class="flex items-center justify-between px-1">
        <h3 class="text-xs font-bold text-pg-ink">协助任务列表</h3>
        <span class="tabular text-[11px] font-medium text-pg-ink-subtle">{{ store.tasks.length }} 项</span>
      </div>

      <div
        v-if="store.tasks.length === 0"
        class="rounded-3xl border border-dashed border-pg-border-strong bg-pg-canvas/60 px-4 py-8 text-center text-xs text-pg-ink-subtle"
      >
        <Users class="mx-auto mb-2.5 h-7 w-7 text-zju-300" aria-hidden="true" />
        <p v-if="store.currentUserId === 303" class="leading-relaxed">
          网格员丙不是最近 2 名候选人，RLS 策略下任务列表返回 0 行。
        </p>
        <p v-else class="leading-relaxed">
          当前暂无协助任务。跳转回放至 08:18:00 临水三级告警，或由家属手动发起协助。
        </p>
      </div>

      <div v-else class="space-y-3">
        <article
          v-for="task in store.tasks"
          :key="task.task_id"
          class="apple-card p-4 text-xs"
        >
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="text-sm font-bold text-pg-ink">任务 #{{ task.task_id }}</span>
                <span
                  v-if="task.level"
                  class="rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold"
                  :class="ALERT_LEVEL_META[task.level]?.chipClass"
                >
                  L{{ task.level }}
                </span>
                <StatusPill :tone="task.end_time ? 'neutral' : task.assignee_id ? 'safe' : 'warning'">
                  {{ task.end_time ? '已结单' : task.assignee_id ? '已接单' : '待接单' }}
                </StatusPill>
              </div>
              <p class="mt-1 text-[11px] text-pg-ink-muted">
                {{ task.community }} · 告警 #{{ task.alert_id }}
                <span v-if="task.event_type"> · {{ formatReason(task.event_type) }}</span>
                <span v-if="task.reasons?.length"> · {{ task.reasons.map(formatReason).join('、') }}</span>
              </p>
            </div>
            <span v-if="task.created_at" class="tabular shrink-0 font-mono text-[10px] text-pg-ink-subtle">
              {{ formatDateTimeCompact(task.created_at) }}
            </span>
          </div>

          <div class="mt-3 grid grid-cols-2 gap-2 rounded-2xl bg-pg-canvas px-3 py-2 text-[11px]">
            <div>
              <span class="text-pg-ink-subtle">发起方式：</span>
              <span class="font-semibold text-pg-ink">
                {{ task.requested_by ? (task.requested_by_name || `账号 ${task.requested_by}`) : '预授权自动派单' }}
              </span>
            </div>
            <div>
              <span class="text-pg-ink-subtle">接单人：</span>
              <span class="font-semibold text-pg-ink">
                {{ task.assignee_id ? (task.assignee_name || `账号 ${task.assignee_id}`) : '暂未接单' }}
              </span>
            </div>
          </div>

          <!-- Spatial Guidance Card (ZJU Blue) -->
          <div
            v-if="task.guidance && !task.end_time"
            class="mt-3 rounded-2xl border border-zju-200 bg-zju-50/75 p-3 text-zju-950"
          >
            <div class="flex items-center gap-1.5 font-bold text-zju-800">
              <Compass class="h-4 w-4" aria-hidden="true" />
              <span>空间指引 (ST_Azimuth / ST_ClosestPoint)</span>
            </div>
            <p class="mt-1.5 text-xs font-bold leading-snug text-pg-ink">
              {{ task.guidance.summary_text }}
            </p>
            <div class="mt-2.5 grid grid-cols-3 gap-2 text-[11px]">
              <div class="rounded-xl bg-white px-2.5 py-1.5 shadow-sm">
                <div class="text-[10px] text-pg-ink-subtle">方位角</div>
                <div class="tabular font-mono font-bold text-zju-900">
                  {{ task.guidance.direction_zh }} {{ task.guidance.azimuth_deg.toFixed(0) }}°
                </div>
              </div>
              <div class="rounded-xl bg-white px-2.5 py-1.5 shadow-sm">
                <div class="text-[10px] text-pg-ink-subtle">直线距离</div>
                <div class="tabular font-mono font-bold text-zju-900">
                  {{ formatMeters(task.guidance.distance_m) }}
                </div>
              </div>
              <div class="rounded-xl bg-white px-2.5 py-1.5 shadow-sm">
                <div class="text-[10px] text-pg-ink-subtle">距最近步道</div>
                <div class="tabular font-mono font-bold text-zju-900">
                  {{ formatMeters(task.guidance.distance_to_walkway_m) }}
                </div>
              </div>
            </div>
            <p
              v-if="task.guidance.nearest_walkway_name"
              class="mt-2 flex items-center gap-1 text-[10px] text-zju-800/80"
            >
              <Navigation class="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>参考步道：{{ task.guidance.nearest_walkway_name }}（直线距离不代表实际步行路线）</span>
            </p>
          </div>

          <!-- Action Buttons -->
          <div class="mt-3 flex flex-wrap items-center gap-2">
            <AppleButton
              v-if="canAccept(task)"
              variant="primary"
              size="sm"
              @click="store.acceptTask(task.task_id)"
            >
              <CheckCircle2 class="h-3.5 w-3.5" aria-hidden="true" />
              <span>立即接单</span>
            </AppleButton>

            <AppleButton
              v-if="!isWorker && store.permissions.can_view_location && !task.end_time && task.assignee_id === null && task.candidate_ids?.length === 2"
              variant="warning"
              size="sm"
              :disabled="runningDemoTaskId === task.task_id"
              @click="runConcurrentDemo(task.task_id)"
            >
              <GitFork class="h-3.5 w-3.5" aria-hidden="true" />
              <span>{{ runningDemoTaskId === task.task_id ? '模拟并发中...' : '受邀人并发抢单验证' }}</span>
            </AppleButton>

            <span
              v-if="task.assignee_id && !task.end_time && !isCurrentUserAssignee(task.assignee_id) && isWorker"
              class="inline-flex items-center gap-1 text-[11px] font-medium text-amber-800"
            >
              <ShieldAlert class="h-3.5 w-3.5" aria-hidden="true" />
              其他网格员已接单，位置保持隐藏
            </span>
          </div>

          <!-- Feedback Input for Assignee -->
          <form
            v-if="!task.end_time && isCurrentUserAssignee(task.assignee_id)"
            class="mt-3 flex gap-2 border-t border-pg-border/80 pt-3"
            @submit.prevent="sendFeedback(task.task_id)"
          >
            <input
              v-model="feedbackDrafts[task.task_id]"
              type="text"
              placeholder="填写现场核实情况（如：已在步道找到老人）"
              class="apple-input h-9 min-w-0 flex-1"
            />
            <AppleButton type="submit" variant="primary" size="md">
              <Send class="h-3.5 w-3.5" aria-hidden="true" />
              <span>反馈</span>
            </AppleButton>
          </form>

          <p
            v-if="task.result"
            class="mt-2.5 rounded-2xl border border-pg-border bg-pg-canvas px-3 py-2 text-[11px] text-pg-ink"
          >
            现场反馈：{{ task.result }}
          </p>
        </article>
      </div>
    </section>
  </div>
</template>
