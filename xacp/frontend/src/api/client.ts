/**
 * Axios client for the XACP control plane.
 *
 * The backend always answers with the ApiResult envelope
 * ``{ success, data, meta } | { success:false, error:{code,message,details} }``
 * (spec §12). ``unwrap`` turns a failed envelope into a thrown ApiError so
 * callers only ever deal with ``data``.
 */
import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios'

export interface ApiEnvelope<T> {
  success: boolean
  data: T
  meta?: Record<string, unknown>
  error?: { code: string; message: string; details?: unknown }
}

export class ApiError extends Error {
  code: string
  details?: unknown
  status?: number

  constructor(code: string, message: string, details?: unknown, status?: number) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.details = details
    this.status = status
  }
}

export const API_BASE = import.meta.env?.VITE_API_BASE ?? '/api/v1'

export const http: AxiosInstance = axios.create({
  baseURL: API_BASE,
  timeout: 20000,
  headers: { 'Content-Type': 'application/json' },
})

/** Attach the operator token (set after login) to every request. */
export function setAuthToken(token: string | null): void {
  if (token) {
    http.defaults.headers.common.Authorization = `Bearer ${token}`
  } else {
    delete http.defaults.headers.common.Authorization
  }
}

/** Generate an Idempotency-Key header for write operations (spec §13). */
export function idempotencyHeaders(key?: string): Record<string, string> {
  const value = key ?? `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
  return { 'Idempotency-Key': value }
}

http.interceptors.response.use(
  (resp) => resp,
  (err) => {
    const payload = err?.response?.data
    if (payload && payload.success === false && payload.error) {
      return Promise.reject(
        new ApiError(payload.error.code, payload.error.message, payload.error.details, err.response.status),
      )
    }
    return Promise.reject(
      new ApiError('NETWORK_ERROR', err?.message ?? '网络请求失败', undefined, err?.response?.status),
    )
  },
)

function unwrap<T>(envelope: ApiEnvelope<T>): T {
  if (envelope && envelope.success === false) {
    const e = envelope.error
    throw new ApiError(e?.code ?? 'UNKNOWN', e?.message ?? '请求失败', e?.details)
  }
  return envelope?.data as T
}

export async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const { data } = await http.get<ApiEnvelope<T>>(url, config)
  return unwrap(data)
}

/** GET that also returns the ``meta`` block (counts, gate results, ...). */
export async function getWithMeta<T>(
  url: string,
  config?: AxiosRequestConfig,
): Promise<{ data: T; meta: Record<string, unknown> }> {
  const { data } = await http.get<ApiEnvelope<T>>(url, config)
  return { data: unwrap(data), meta: data?.meta ?? {} }
}

export async function post<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const { data } = await http.post<ApiEnvelope<T>>(url, body ?? undefined, config)
  return unwrap(data)
}

/** POST for state-changing platform writes; always carries an Idempotency-Key. */
export async function postIdempotent<T>(url: string, body?: unknown, key?: string): Promise<T> {
  return post<T>(url, body, { headers: idempotencyHeaders(key) })
}

export async function patch<T>(url: string, body?: unknown): Promise<T> {
  const { data } = await http.patch<ApiEnvelope<T>>(url, body ?? undefined)
  return unwrap(data)
}

export async function del<T>(url: string): Promise<T> {
  const { data } = await http.delete<ApiEnvelope<T>>(url)
  return unwrap(data)
}
