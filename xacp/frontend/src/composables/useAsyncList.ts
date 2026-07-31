/** Minimal fetch-list helper: loading / error / data + manual refresh + polling. */
import { ElMessage } from 'element-plus'
import { onMounted, onUnmounted, ref, type Ref } from 'vue'

export interface AsyncList<T> {
  data: Ref<T[]>
  loading: Ref<boolean>
  error: Ref<string | null>
  refresh: () => Promise<void>
}

export function useAsyncList<T>(
  loader: () => Promise<T[]>,
  options: { immediate?: boolean; pollMs?: number; silent?: boolean } = {},
): AsyncList<T> {
  const { immediate = true, pollMs, silent = false } = options
  const data = ref<T[]>([]) as Ref<T[]>
  const loading = ref(false)
  const error = ref<string | null>(null)
  let timer: ReturnType<typeof setInterval> | null = null

  async function refresh(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      data.value = (await loader()) ?? []
    } catch (e) {
      error.value = (e as Error).message
      data.value = []
      if (!silent) ElMessage.error(error.value)
    } finally {
      loading.value = false
    }
  }

  onMounted(() => {
    if (immediate) void refresh()
    if (pollMs) timer = setInterval(() => void refresh(), pollMs)
  })

  onUnmounted(() => {
    if (timer) clearInterval(timer)
  })

  return { data, loading, error, refresh }
}

/** Wrap an action with a toast + automatic list refresh. */
export async function runAction(
  fn: () => Promise<unknown>,
  okMessage: string,
  after?: () => Promise<void> | void,
): Promise<void> {
  try {
    await fn()
    ElMessage.success(okMessage)
    await after?.()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}
