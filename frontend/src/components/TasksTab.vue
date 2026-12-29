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
    <!-- Manual Assist Trigger -->
    <section
      v-if="activeAlert && canRequestAssist && !hasOpenTaskForAlert"
      class="flex items-center justify-between gap-3 rounded-xl border border-zju-200 bg-zju-50/70 px-3.5 py-3 text-xs"
    >
      <div class="min-w-0">
        <div class="font-semibold text-zju-950">
          告警 #{{ activeAlert.alert_id }} 尚未呼叫社区协助
        </div>
        <p class="mt-0.5 text-[11px] text-slate-600">
          将优先通知同社区距离最近的 2 名在岗网格员
        </p>
      </div>
      <AppleButton
        variant="primary"
        size="sm"
        :pill="false"
        @click="store.requestAssist(activeAlert.alert_id)"
      >
        <UserPlus class="h-3.5 w-3.5" aria-hidden="true" />
        <span>发起协助</span>
      </AppleButton>
    </section>

    <!-- Worker Privacy Notice -->
    <div
      v-if="isWorker"
      class="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-[11px] leading-relaxed text-slate-600"
    >
      <Lock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
      <span>接单后可查看老人最新位置和前往路线，家属确认平安后将自动收回位置查看权限。</span>
    </div>

    <!-- Concurrent Accept Verification Result -->
    <section
      v-if="store.concurrentDemoResult"
      class="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs"
      aria-label="受邀人并发抢单验证结果"
    >
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 font-semibold text-slate-900">
          <GitFork class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
          <span>同时接单测试结果（任务 #{{ store.concurrentDemoResult.task_id }}）</span>
        </div>
        <StatusPill
          v-if="store.concurrentDemoResult.winner_name || store.concurrentDemoResult.winner_id"
          tone="safe"
        >
          已指派：{{ store.concurrentDemoResult.winner_name || `#${store.concurrentDemoResult.winner_id}` }}
        </StatusPill>
      </div>
      <div class="mt-2.5 grid grid-cols-2 gap-2">
        <div
          v-for="r in store.concurrentDemoResult.results"
          :key="r.user_id"
          class="rounded-lg border px-2.5 py-2 text-[11px]"
          :class="
            r.accepted || r.success
              ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
              : 'border-amber-200 bg-amber-50 text-amber-950'
          "
        >
          <div class="flex items-center justify-between font-semibold">
            <span>{{ r.name || `#${r.user_id}` }}</span>
            <span class="font-mono text-[10px]">
              {{ r.status_code ?? (r.accepted || r.success ? 200 : 409) }}
            </span>
          </div>
          <p class="mt-0.5 text-[11px] opacity-90">
            {{ r.accepted || r.success ? '接单成功' : '已被他人接单' }}
          </p>
        </div>
      </div>
    </section>

    <!-- Tasks List -->
    <section class="space-y-2.5">
      <div class="flex items-center justify-between">
        <h3 class="text-xs font-semibold text-slate-800">协助工单</h3>
        <span class="tabular text-[11px] text-slate-400">共 {{ store.tasks.length }} 条</span>
      </div>

      <div
        v-if="store.tasks.length === 0"
        class="rounded-xl border border-dashed border-slate-200 px-4 py-8 text-center text-xs text-slate-500"
      >
        <Users class="mx-auto mb-2 h-5 w-5 text-slate-300" aria-hidden="true" />
        <p class="font-medium text-slate-700">
          {{ isWorker ? '当前没有分派给您的协助任务' : '暂无社区协助工单' }}
        </p>
        <p class="mt-1 text-[11px] text-slate-400">
          {{
            isWorker
              ? '仅在附近出现紧急告警并邀请您前往协助时，这里才会显示任务。'
              : '触发紧急告警或手动发起协助后，工单进度会在这里实时更新。'
          }}
        </p>
      </div>

      <div v-else class="divide-y divide-slate-200 border-y border-slate-200">
        <article v-for="task in store.tasks" :key="task.task_id" class="py-3.5 text-xs">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="font-bold text-slate-900">工单 #{{ task.task_id }}</span>
                <span
                  v-if="task.level"
                  class="rounded border px-1.5 py-0.5 font-mono text-[10px] font-bold leading-none"
                  :class="ALERT_LEVEL_META[task.level]?.chipClass"
                >
                  L{{ task.level }}
                </span>
                <StatusPill :tone="task.end_time ? 'neutral' : task.assignee_id ? 'safe' : 'warning'">
                  {{ task.end_time ? '已完成' : task.assignee_id ? '前往核实' : '待接单' }}
                </StatusPill>
              </div>
              <p class="mt-1 text-[11px] text-slate-500">
                {{ task.community }}，关联告警 #{{ task.alert_id }}
                <span v-if="task.reasons?.length">
                  （{{ task.reasons.map(formatReason).join('、') }}）
                </span>
              </p>
            </div>
            <span v-if="task.created_at" class="tabular shrink-0 font-mono text-[11px] text-slate-400">
              {{ formatDateTimeCompact(task.created_at) }}
            </span>
          </div>

          <dl class="mt-2.5 grid grid-cols-2 gap-2 rounded-lg bg-slate-50 px-3 py-2 text-[11px]">
            <div>
              <dt class="inline text-slate-500">发起方式：</dt>
              <dd class="inline font-medium text-slate-900">
                {{ task.requested_by ? (task.requested_by_name || `#${task.requested_by}`) : '系统自动呼叫' }}
              </dd>
            </div>
            <div>
              <dt class="inline text-slate-500">接单人员：</dt>
              <dd class="inline font-medium text-slate-900">
                {{ task.assignee_id ? (task.assignee_name || `#${task.assignee_id}`) : '等待接单' }}
              </dd>
            </div>
          </dl>

          <!-- Spatial Guidance -->
          <div
            v-if="task.guidance && !task.end_time"
            class="mt-2.5 rounded-xl border border-zju-200 bg-zju-50/55 p-3 text-slate-900"
          >
            <div class="flex items-center gap-1.5 text-[11px] font-semibold text-zju-800">
              <Compass class="h-3.5 w-3.5" aria-hidden="true" />
              <span>前往指引</span>
            </div>
            <p class="mt-1 text-xs font-semibold leading-snug text-slate-900">
              {{ task.guidance.summary_text }}
            </p>
            <p v-if="task.guidance.walk_path" class="mt-1 text-[11px] font-medium text-emerald-800">
              绿色道路参考段约 {{ formatMeters(task.guidance.walk_path_m) }}
            </p>
            <div class="mt-2.5 grid grid-cols-3 divide-x divide-zju-200/70 border-t border-zju-200/70 pt-2 text-[11px]">
              <div class="pr-2">
                <div class="text-[10px] text-slate-500">大致方向</div>
                <div class="tabular mt-0.5 font-semibold text-slate-900">
                  {{ task.guidance.direction_zh }} {{ task.guidance.azimuth_deg.toFixed(0) }}°
                </div>
              </div>
              <div class="px-2">
                <div class="text-[10px] text-slate-500">直线距离</div>
                <div class="tabular mt-0.5 font-semibold text-slate-900">
                  {{ formatMeters(task.guidance.distance_m) }}
                </div>
              </div>
              <div class="pl-2">
                <div class="text-[10px] text-slate-500">距参考步道</div>
                <div class="tabular mt-0.5 font-semibold text-slate-900">
                  {{ formatMeters(task.guidance.distance_to_walkway_m) }}
                </div>
              </div>
            </div>
            <p
              v-if="task.guidance.nearest_walkway_name"
              class="mt-2 flex items-center gap-1 text-[11px] text-slate-600"
            >
              <Navigation class="h-3 w-3 shrink-0 text-zju-700" aria-hidden="true" />
              <span>附近参考路：{{ task.guidance.nearest_walkway_name }}</span>
            </p>
          </div>

          <!-- Actions -->
          <div class="mt-2.5 flex flex-wrap items-center gap-2">
            <AppleButton
              v-if="canAccept(task)"
              variant="primary"
              size="sm"
              :pill="false"
              @click="store.acceptTask(task.task_id)"
            >
              <CheckCircle2 class="h-3.5 w-3.5" aria-hidden="true" />
              <span>立即接单</span>
            </AppleButton>

            <AppleButton
              v-if="
                !isWorker &&
                store.permissions.can_view_location &&
                !task.end_time &&
                task.assignee_id === null &&
                task.candidate_ids?.length === 2
              "
              variant="secondary"
              size="xs"
              :pill="false"
              :disabled="runningDemoTaskId === task.task_id"
              @click="runConcurrentDemo(task.task_id)"
            >
              <GitFork class="h-3.5 w-3.5" aria-hidden="true" />
              <span>{{ runningDemoTaskId === task.task_id ? '测试中...' : '模拟同时接单' }}</span>
            </AppleButton>

            <span
              v-if="task.assignee_id && !task.end_time && !isCurrentUserAssignee(task.assignee_id) && isWorker"
              class="inline-flex items-center gap-1 text-[11px] font-medium text-amber-800"
            >
              <ShieldAlert class="h-3.5 w-3.5" aria-hidden="true" />
              已有其他网格员接单前往
            </span>
          </div>

          <!-- Feedback Input -->
          <form
            v-if="!task.end_time && isCurrentUserAssignee(task.assignee_id)"
            class="mt-3 flex gap-1.5 border-t border-slate-100 pt-2.5"
            @submit.prevent="sendFeedback(task.task_id)"
          >
            <input
              v-model="feedbackDrafts[task.task_id]"
              type="text"
              placeholder="填写到场核实情况，例如：已见到老人，状态平稳"
              class="apple-input h-8 min-w-0 flex-1"
            />
            <AppleButton type="submit" variant="primary" size="sm" :pill="false">
              <Send class="h-3 w-3" aria-hidden="true" />
              <span>提交</span>
            </AppleButton>
          </form>

          <p
            v-if="task.result"
            class="mt-2.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-[11px] text-slate-800"
          >
            <span class="font-semibold text-slate-600">现场反馈：</span>{{ task.result }}
          </p>
        </article>
      </div>
    </section>
  </div>
</template>
