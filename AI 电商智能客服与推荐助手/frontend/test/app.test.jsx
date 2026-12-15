// 路由 + 鉴权 + 页面装配测试。
import React from 'react';
import { describe, it, expect, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { AppRoutes } from '../src/App.jsx';
import { AuthProvider } from '../src/state/auth.jsx';
import { ThemeProvider } from '../src/theme/ThemeProvider.jsx';

function makeClient() {
  return {
    async request(_method, path) {
      if (path === '/auth/login') {
        return { access_token: 'tok', user: { id: 1, username: 'alice', role: 'customer' } };
      }
      if (path === '/products') return { items: [], total: 0 };
      return null;
    },
  };
}

function renderApp(entry = '/') {
  return render(
    <ThemeProvider>
      <AuthProvider client={makeClient()}>
        <MemoryRouter initialEntries={[entry]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
});

describe('路由与鉴权', () => {
  it('未登录访问受保护路由 → 重定向登录页', () => {
    renderApp('/chat');
    expect(screen.getByText('登录')).toBeTruthy();
  });

  it('已登录访问首页 → 显示欢迎语', () => {
    localStorage.setItem('token', 'tok');
    localStorage.setItem('user', JSON.stringify({ id: 1, username: 'alice', role: 'customer' }));
    renderApp('/');
    expect(screen.getByText(/欢迎回来/)).toBeTruthy();
  });

  it('已登录访问智能客服 → 显示侧边导航 + 输入框', () => {
    localStorage.setItem('token', 'tok');
    localStorage.setItem('user', JSON.stringify({ id: 1, username: 'alice', role: 'customer' }));
    renderApp('/chat');
    expect(screen.getByText('智能客服')).toBeTruthy();
    expect(screen.getByPlaceholderText('输入消息...')).toBeTruthy();
  });

  it('登录成功 → 跳转首页', async () => {
    const { container } = renderApp('/login');
    fireEvent.change(screen.getByTestId('username'), { target: { value: 'alice' } });
    fireEvent.change(screen.getByTestId('password'), { target: { value: 'secret' } });
    fireEvent.submit(container.querySelector('form'));
    await waitFor(() => expect(screen.getByText(/欢迎回来/)).toBeTruthy());
    expect(localStorage.getItem('token')).toBe('tok');
  });
});
