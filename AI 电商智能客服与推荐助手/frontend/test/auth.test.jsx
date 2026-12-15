// 鉴权状态管理测试：登录落 localStorage / 登出清空 / 初始恢复。
import React from 'react';
import { describe, it, expect, beforeEach } from 'vitest';
import { act, renderHook } from '@testing-library/react';

import { AuthProvider, useAuth } from '../src/state/auth.jsx';

function mockClient() {
  return {
    async request(_method, _path, _params, body) {
      return { access_token: 'tok', user: { id: 1, username: body.username, role: 'customer' } };
    },
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe('AuthProvider 鉴权状态', () => {
  it('登录：token/user 落 localStorage 且 isAuthed', async () => {
    const wrapper = ({ children }) => <AuthProvider client={mockClient()}>{children}</AuthProvider>;
    const { result } = renderHook(() => useAuth(), { wrapper });
    await act(async () => {
      await result.current.login('alice', 'secret');
    });
    expect(result.current.isAuthed).toBe(true);
    expect(result.current.user.username).toBe('alice');
    expect(localStorage.getItem('token')).toBe('tok');
  });

  it('初始：从 localStorage 恢复登录态', () => {
    localStorage.setItem('token', 'tok');
    localStorage.setItem('user', JSON.stringify({ id: 1, username: 'alice', role: 'customer' }));
    const wrapper = ({ children }) => <AuthProvider client={mockClient()}>{children}</AuthProvider>;
    const { result } = renderHook(() => useAuth(), { wrapper });
    expect(result.current.isAuthed).toBe(true);
    expect(result.current.user.username).toBe('alice');
  });

  it('登出：清空状态与 localStorage', () => {
    localStorage.setItem('token', 'tok');
    localStorage.setItem('user', JSON.stringify({ id: 1, username: 'alice' }));
    const wrapper = ({ children }) => <AuthProvider client={mockClient()}>{children}</AuthProvider>;
    const { result } = renderHook(() => useAuth(), { wrapper });
    act(() => result.current.logout());
    expect(result.current.isAuthed).toBe(false);
    expect(localStorage.getItem('token')).toBe(null);
  });
});
