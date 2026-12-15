// 前端 API 客户端（请求层）：统一入口 request，axios + token 注入 + 信封解包 + 错误分发。
import axios from 'axios';

// 开发默认直连 localhost:8000；生产经 nginx 反代（VITE_API_BASE_URL=/api）
export const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
export const TIMEOUT = 10_000;
export const TOKEN_KEY = 'token';
// 白名单路径（跳过 token，对齐模板 8 鉴权白名单）
export const AUTH_WHITELIST = ['/auth/login', '/auth/register', '/auth/refresh', '/health'];

export class ApiError extends Error {
  constructor(message, { status, code, fieldErrors = [], retryable = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
    this.retryable = retryable;
  }
}

export class ApiClient {
  constructor({
    axiosInstance,
    onUnauthorized,
    onForbidden,
    onValidationError,
    onServerError,
    getToken,
  } = {}) {
    this.axios = axiosInstance || axios.create({ baseURL: BASE_URL, timeout: TIMEOUT });
    this.onUnauthorized = onUnauthorized || (() => {});
    this.onForbidden = onForbidden || (() => {});
    this.onValidationError = onValidationError || (() => {});
    this.onServerError = onServerError || (() => {});
    this.getToken = getToken || (() => {
      try {
        return typeof localStorage !== 'undefined' ? localStorage.getItem(TOKEN_KEY) : null;
      } catch {
        return null;
      }
    });
    this.pending = new Map(); // key -> AbortController（防重复提交 + 可取消）
  }

  isLoading() {
    return this.pending.size > 0;
  }

  cancelAll() {
    for (const controller of this.pending.values()) {
      controller && controller.abort();
    }
  }

  _key(method, path, params, body) {
    return `${method} ${path} ${JSON.stringify(params || {})} ${JSON.stringify(body || {})}`;
  }

  async request(method, path, params, body, options = {}) {
    const key = this._key(method, path, params, body);
    // 只对变更类请求（POST/PUT/DELETE）做「防重复提交」；GET 幂等，不去重（避免 StrictMode 双挂载误报）
    const mutating = method !== 'GET' && method !== 'HEAD';
    if (mutating && options.dedup !== false && this.pending.has(key)) {
      throw new ApiError('请求进行中，请勿重复提交', { code: 'DUPLICATE' });
    }
    const controller = new AbortController();
    this.pending.set(key, controller);

    const headers = { 'Content-Type': 'application/json' };
    if (!AUTH_WHITELIST.includes(path)) {
      const token = this.getToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
    }

    try {
      const response = await this.axios.request({
        method, url: path, params, data: body, headers,
        signal: options.signal || controller.signal, timeout: TIMEOUT,
      });
      const envelope = response.data;
      // 信封解包（模板 8）：{code, data, message}
      if (envelope && envelope.code === 'OK') {
        return envelope.data;
      }
      throw new ApiError('响应信封格式错误', { code: 'BAD_ENVELOPE' });
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (error.name === 'AbortError' || error.code === 'ERR_CANCELED') {
        throw new ApiError('请求已取消', { code: 'CANCELED' });
      }
      if (error.isAxiosError && !error.response) {
        // 网络超时 / 断网
        throw new ApiError('网络错误或超时，请重试', { code: 'NETWORK', retryable: true });
      }
      if (error.response) {
        this._dispatch(error.response);
        throw this._toApiError(error.response);
      }
      throw new ApiError(String(error), { code: 'UNKNOWN' });
    } finally {
      this.pending.delete(key);
    }
  }

  // 错误统一分发（各页面禁止各写一套）
  _dispatch(response) {
    const status = response.status;
    const data = response.data || {};
    if (status === 401) {
      this.onUnauthorized(); // 跳登录
    } else if (status === 403) {
      this.onForbidden('无权限访问该资源'); // 不泄露数据
    } else if (status === 422) {
      this.onValidationError(data.detail || []); // 字段级错误
    } else if (status >= 500) {
      this.onServerError(data.detail || '服务器内部错误，请稍后重试'); // 兜底，不白屏
    }
  }

  _toApiError(response) {
    const status = response.status;
    const data = response.data || {};
    if (status === 401) return new ApiError(data.detail || '未认证', { status, code: data.error_code || 'AUTHENTICATION_REQUIRED' });
    if (status === 403) return new ApiError('无权限访问', { status, code: 'FORBIDDEN' });
    if (status === 422) return new ApiError('校验失败', { status, code: 'VALIDATION_ERROR', fieldErrors: data.detail || [] });
    if (status >= 500) return new ApiError('服务器错误', { status, code: 'INTERNAL_ERROR' });
    return new ApiError(data.detail || '请求失败', { status, code: data.error_code });
  }
}

export function createClient(options) {
  return new ApiClient(options);
}
