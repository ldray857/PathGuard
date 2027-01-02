<script setup lang="ts">
import { computed, ref } from 'vue'
import { CheckCircle2, Compass, GitFork, Navigation, Send, ShieldAlert, Users } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { ALERT_LEVEL_META, formatDateTimeCompact, formatMeters, formatReason } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

defineProps<{ demo?: boolean }>()
const store = usePathGuardStore()
const feedbackDrafts = ref<Record<number, string>>({})
const runningDemoTaskId = ref<number | null>(null)

const isWorker = computed(() => store.currentRole === 'worker')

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
  if (await store.submitTaskFeedback(taskId, text)) feedbackDrafts.value[taskId] = ''
}
</script>

<template>
  <div data-tasks class="space-y-4 text-[14px]">
    <!-- Concurrent Accept Result -->
    <section
      v-if="store.concurrentDemoResult"
      class="pg-group-list p-4 text-[13px]"
      aria-label="并发接单测试结果"
    >
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 font-semibold text-pg-ink">
          <GitFork class="h-4 w-4 text-zju-800" aria-hidden="true" />
          <span>同时接单结果（工单 #{{ store.concurrentDemoResult.task_id }}）</span>
        </div>
        <StatusPill
          v-if="store.concurrentDemoResult.winner_name || store.concurrentDemoResult.winner_id"
          tone="safe"
        >
          已派给 {{ store.concurrentDemoResult.winner_name || `账号 ${store.concurrentDemoResult.winner_id}` }}
        </StatusPill>
      </div>
      <div class="mt-2.5 grid grid-cols-2 gap-2">
        <div
          v-for="r in store.concurrentDemoResult.results"
          :key="r.user_id"
          class="rounded-lg border px-3 py-2"
          :class="
            r.accepted || r.success
              ? 'border-zju-200 bg-zju-50 text-zju-950'
              : 'border-amber-200 bg-amber-50 text-amber-950'
          "
        >
          <div class="flex items-center justify-between font-medium">
            <span>{{ r.name || `账号 ${r.user_id}` }}</span>
            <span class="font-mono text-[13px]">
              {{ r.status_code ?? (r.accepted || r.success ? 200 : 409) }}
            </span>
          </div>
          <p class="mt-0.5 text-[13px]">{{ r.accepted || r.success ? '接单成功' : '已被他人接单' }}</p>
        </div>
      </div>
    </section>

    <div
      v-if="!store.tasks.length"
      class="pg-group-list px-4 py-10 text-center text-[14px] text-pg-ink-muted"
    >
      <Users class="mx-auto mb-2 h-6 w-6 text-slate-300" aria-hidden="true" />
      <p class="font-medium text-pg-ink-secondary">{{ isWorker ? '暂无待处理工单' : '暂无协助工单' }}</p>
      <p class="mt-1 text-[13px] text-pg-ink-muted">发起协助或触发求助后，工单会在这里实时显示。</p>
    </div>

    <div v-else class="pg-group-list overflow-hidden">
      <article v-for="task in store.tasks" :key="task.task_id" class="p-4 text-[13px]">
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-[15px] font-semibold text-pg-ink">工单 #{{ task.task_id }}</span>
              <span
                v-if="task.level"
                class="rounded border px-1.5 py-0.5 font-mono text-[13px] font-bold leading-none"
                :class="ALERT_LEVEL_META[task.level]?.chipClass"
              >
                L{{ task.level }}
              </span>
              <StatusPill :tone="task.end_time ? 'neutral' : task.assignee_id ? 'safe' : 'warning'">
                {{ task.end_time ? '已完成' : task.assignee_id ? '处理中' : '待接单' }}
              </StatusPill>
            </div>
            <p class="mt-1 text-pg-ink-muted">
              {{ task.community }} · 告警 #{{ task.alert_id }}
              <span v-if="task.reasons?.length">（{{ task.reasons.map(formatReason).join('、') }}）</span>
            </p>
          </div>
          <span v-if="task.created_at" class="tabular shrink-0 font-mono text-[13px] text-pg-ink-muted">
            {{ formatDateTimeCompact(task.created_at) }}
          </span>
        </div>

        <dl class="mt-3 grid grid-cols-2 gap-2 rounded-lg border border-pg-border/70 bg-pg-subtle px-3 py-2">
          <div>
            <dt class="inline text-pg-ink-muted">发起：</dt>
            <dd class="inline font-medium text-pg-ink">
              {{ task.requested_by ? task.requested_by_name || `账号 ${task.requested_by}` : '自动呼叫' }}
            </dd>
          </div>
          <div>
            <dt class="inline text-pg-ink-muted">接单：</dt>
            <dd class="inline font-medium text-pg-ink">
              {{ task.assignee_id ? task.assignee_name || `账号 ${task.assignee_id}` : '等待接单' }}
            </dd>
          </div>
        </dl>

        <div
          v-if="task.guidance && !task.end_time"
          class="mt-3 rounded-lg border border-zju-200 bg-zju-50 p-3 text-pg-ink"
        >
          <div class="flex items-center gap-1.5 text-[13px] font-semibold text-zju-800">
            <Compass class="h-3.5 w-3.5" aria-hidden="true" />
            <span>前往路线</span>
          </div>
          <p class="mt-1 text-[14px] font-medium">{{ task.guidance.summary_text }}</p>
          <p v-if="task.guidance.walk_path" class="mt-0.5 text-[13px] font-medium text-zju-700">
            步行参考路径约 {{ formatMeters(task.guidance.walk_path_m) }}
          </p>
          <div class="mt-2 grid grid-cols-3 divide-x divide-zju-200 border-t border-zju-200 pt-2 text-[13px]">
            <div class="pr-2">
              <div class="text-pg-ink-muted">方向</div>
              <div class="tabular font-semibold">{{ task.guidance.direction_zh }} {{ task.guidance.azimuth_deg.toFixed(0) }}°</div>
            </div>
            <div class="px-2">
              <div class="text-pg-ink-muted">距离</div>
              <div class="tabular font-semibold">{{ formatMeters(task.guidance.distance_m) }}</div>
            </div>
            <div class="pl-2">
              <div class="text-pg-ink-muted">距步道</div>
              <div class="tabular font-semibold">{{ formatMeters(task.guidance.distance_to_walkway_m) }}</div>
            </div>
          </div>
          <p v-if="task.guidance.nearest_walkway_name" class="mt-1.5 flex items-center gap-1 text-[13px] text-pg-ink-secondary">
            <Navigation class="h-3 w-3 text-zju-800" aria-hidden="true" />
            {{ task.guidance.nearest_walkway_name }}
          </p>
        </div>

        <div class="mt-3 flex flex-wrap items-center gap-2">
          <AppleButton
            v-if="canAccept(task)"
            variant="primary"
            size="sm"
            :pill="false"
            @click="store.acceptTask(task.task_id)"
          >
            <CheckCircle2 class="h-3.5 w-3.5" />
            <span>接单前往</span>
          </AppleButton>

          <AppleButton
            v-if="
              demo &&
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
            <GitFork class="h-3.5 w-3.5" />
            <span>{{ runningDemoTaskId === task.task_id ? '测试中...' : '模拟同时接单' }}</span>
          </AppleButton>

          <span
            v-if="task.assignee_id && !task.end_time && !isCurrentUserAssignee(task.assignee_id) && isWorker"
            class="inline-flex items-center gap-1 text-[13px] font-medium text-amber-700"
          >
            <ShieldAlert class="h-3.5 w-3.5" />
            已有其他网格员接单
          </span>
        </div>

        <form
          v-if="!task.end_time && isCurrentUserAssignee(task.assignee_id)"
          class="mt-3 flex gap-2 border-t border-pg-border pt-2.5"
          @submit.prevent="sendFeedback(task.task_id)"
        >
          <input
            v-model="feedbackDrafts[task.task_id]"
            type="text"
            placeholder="填写现场情况，例如：已见到老人，准备护送回家"
            class="apple-input h-8 min-w-0 flex-1"
          />
          <AppleButton type="submit" variant="primary" size="sm" :pill="false">
            <Send class="h-3 w-3" aria-hidden="true" />
            <span>提交</span>
          </AppleButton>
        </form>

        <p v-if="task.result" class="mt-2.5 rounded-lg border border-pg-border/70 bg-pg-subtle px-3 py-2 text-[13px] text-pg-ink-secondary">
          <span class="font-medium text-pg-ink-muted">现场反馈：</span>{{ task.result }}
        </p>
      </article>
    </div>
  </div>
</template>
