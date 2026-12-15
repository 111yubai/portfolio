// 端点清单测试：v1 chat 端点已登记。
import { describe, it, expect } from 'vitest';

import { ENDPOINTS } from '../src/api/endpoints.mjs';

describe('ENDPOINTS 清单', () => {
  it('包含 v1 chat 端点', () => {
    expect(ENDPOINTS.v1Chat).toBe('/v1/chat');
    expect(ENDPOINTS.v1ChatApprove).toBe('/v1/chat/approve');
    expect(ENDPOINTS.v1ChatResume).toBe('/v1/chat/resume');
  });
});
