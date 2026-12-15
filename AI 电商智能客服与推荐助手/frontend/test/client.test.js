// 前端 API 客户端测试（vitest）：解包 / 401 / 403 / 422 / 500 / 超时 / token 注入 / 去重。
import { test, expect } from 'vitest';

import { ApiClient, ApiError, createClient } from '../src/api/client.mjs';


function mockAxios(handler) {
  const instance = {
    calls: [],
    async request(config) {
      instance.calls.push(config);
      const result = handler(config);
      if (result instanceof Error) throw result;
      return result;
    },
  };
  return instance;
}

function okEnvelope(data) {
  return { data: { code: 'OK', data, message: 'success' } };
}

function axiosError(status, data = {}) {
  const err = new Error(`Request failed with status code ${status}`);
  err.isAxiosError = true;
  err.response = { status, data };
  return err;
}

function networkError() {
  const err = new Error('Network Error');
  err.isAxiosError = true;
  err.response = undefined;
  return err;
}


test('成功 200 解包返回 data', async () => {
  const mock = mockAxios(() => okEnvelope({ id: 1, name: '蓝牙耳机' }));
  const client = createClient({ axiosInstance: mock });
  const data = await client.request('GET', '/products/1');
  expect(data).toEqual({ id: 1, name: '蓝牙耳机' });
});


test('401 触发跳登录', async () => {
  let called = 0;
  const mock = mockAxios(() => axiosError(401, { detail: '未认证', error_code: 'AUTHENTICATION_REQUIRED' }));
  const client = createClient({ axiosInstance: mock, onUnauthorized: () => { called++; } });
  let caught;
  try {
    await client.request('GET', '/orders');
  } catch (e) {
    caught = e;
  }
  expect(caught).toBeInstanceOf(ApiError);
  expect(caught.status).toBe(401);
  expect(called).toBe(1);
});


test('403 提示无权限', async () => {
  let msg = '';
  const mock = mockAxios(() => axiosError(403, { detail: '越权', error_code: 'FORBIDDEN' }));
  const client = createClient({ axiosInstance: mock, onForbidden: (m) => { msg = m; } });
  await expect(client.request('DELETE', '/products/1')).rejects.toBeInstanceOf(ApiError);
  expect(msg).toMatch(/无权限/);
});


test('422 字段级错误展示', async () => {
  const fieldErrors = [{ field: 'rating', message: 'rating 越界' }];
  let received = [];
  const mock = mockAxios(() => axiosError(422, { detail: fieldErrors, error_code: 'VALIDATION_ERROR' }));
  const client = createClient({ axiosInstance: mock, onValidationError: (fe) => { received = fe; } });
  let caught;
  try {
    await client.request('POST', '/reviews', null, { rating: 9 });
  } catch (e) {
    caught = e;
  }
  expect(caught.fieldErrors.length).toBe(1);
  expect(caught.fieldErrors[0].field).toBe('rating');
  expect(received[0].field).toBe('rating');
});


test('500 兜底提示不白屏', async () => {
  let msg = '';
  const mock = mockAxios(() => axiosError(500, { detail: '内部错误', error_code: 'INTERNAL_ERROR' }));
  const client = createClient({ axiosInstance: mock, onServerError: (m) => { msg = m; } });
  await expect(client.request('GET', '/products')).rejects.toBeInstanceOf(ApiError);
  expect(msg).toMatch(/错误|稍后/);
});


test('网络超时报错可重试', async () => {
  const mock = mockAxios(() => networkError());
  const client = createClient({ axiosInstance: mock });
  let caught;
  try {
    await client.request('GET', '/products');
  } catch (e) {
    caught = e;
  }
  expect(caught).toBeInstanceOf(ApiError);
  expect(caught.retryable).toBe(true);
  expect(caught.code).toBe('NETWORK');
});


test('token 自动注入 Authorization', async () => {
  const mock = mockAxios(() => okEnvelope(null));
  const client = createClient({ axiosInstance: mock, getToken: () => 'tok123' });
  await client.request('GET', '/products');
  expect(mock.calls[0].headers['Authorization']).toBe('Bearer tok123');
});


test('白名单路径不注入 token', async () => {
  const mock = mockAxios(() => okEnvelope({ ok: true }));
  const client = createClient({ axiosInstance: mock, getToken: () => 'tok123' });
  await client.request('POST', '/auth/login', null, { username: 'a', password: 'b' });
  expect(mock.calls[0].headers['Authorization']).toBeUndefined();
});


test('变更类请求防重复提交', async () => {
  let resolveFirst;
  const gate = new Promise((r) => { resolveFirst = r; });
  let n = 0;
  const mock = {
    async request() {
      n++;
      if (n === 1) return gate.then(() => okEnvelope(null));
      return okEnvelope(null);
    },
  };
  const client = createClient({ axiosInstance: mock });
  const p1 = client.request('POST', '/products', null, { sku: 'P1' });
  await expect(client.request('POST', '/products', null, { sku: 'P1' })).rejects.toThrow(/重复提交/);
  resolveFirst();
  await p1;
});


test('GET 幂等不去重（StrictMode 双挂载安全）', async () => {
  let n = 0;
  const mock = {
    async request() {
      n++;
      return okEnvelope(null);
    },
  };
  const client = createClient({ axiosInstance: mock });
  await client.request('GET', '/products');
  await client.request('GET', '/products'); // 第二次同 key 不应抛错
  expect(n).toBe(2);
});
