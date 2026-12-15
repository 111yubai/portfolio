// 角色化 UI 测试：菜单白名单 + 路由守卫 + 登录/注册切换。
import React from 'react';
import { describe, it, expect, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { AppRoutes } from '../src/App.jsx';
import { canAccess, menuForRole } from '../src/config/nav.js';
import { AuthProvider } from '../src/state/auth.jsx';
import { ThemeProvider } from '../src/theme/ThemeProvider.jsx';

function makeClient() {
  return {
    async request(_method, path) {
      if (path === '/products') return { items: [], total: 0 };
      if (path === '/tickets') return { items: [], total: 0 };
      return null;
    },
  };
}

function renderAs(role, entry = '/') {
  localStorage.setItem('token', 'tok');
  localStorage.setItem('user', JSON.stringify({ id: 1, username: 'u', role }));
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

describe('角色菜单白名单（纯函数）', () => {
  it('三个角色菜单各不相同', () => {
    expect(menuForRole('customer').map((m) => m.key)).toEqual(['/', '/chat', '/recommend', '/products', '/cart', '/orders']);
    expect(menuForRole('agent').map((m) => m.key)).toEqual(['/', '/chat', '/tickets', '/vision']);
    expect(menuForRole('admin').map((m) => m.key)).toEqual(['/', '/admin', '/admin/ops', '/knowledge', '/warnings', '/config', '/tickets', '/vision']);
  });

  it('canAccess 按角色放行', () => {
    expect(canAccess('customer', '/tickets')).toBe(false);
    expect(canAccess('agent', '/tickets')).toBe(true);
    expect(canAccess('admin', '/chat')).toBe(false);
    expect(canAccess('admin', '/admin')).toBe(true);
    expect(canAccess('customer', '/chat')).toBe(true);
  });
});

describe('角色化界面', () => {
  it('客户看不到「工单工作台」菜单', () => {
    renderAs('customer');
    expect(screen.queryByText('工单工作台')).toBeFalsy();
    expect(screen.getAllByText('智能客服').length).toBeGreaterThan(0);
  });

  it('客服能看到「工单工作台」菜单', () => {
    renderAs('agent');
    expect(screen.getAllByText('工单工作台').length).toBeGreaterThan(0);
  });

  it('管理员能看到「商品管理」菜单', () => {
    renderAs('admin');
    expect(screen.getAllByText('商品管理').length).toBeGreaterThan(0);
    expect(screen.getAllByText('运营数据').length).toBeGreaterThan(0);
  });

  it('客户直接访问 /tickets 被重定向回首页', () => {
    renderAs('customer', '/tickets');
    expect(screen.getByText(/欢迎回来/)).toBeTruthy();
  });

  it('客服访问 /tickets 正常渲染工单页', async () => {
    renderAs('agent', '/tickets');
    await waitFor(() => expect(screen.getByText('暂无工单')).toBeTruthy());
  });

  it('客户访问 /admin 被重定向回首页', () => {
    renderAs('customer', '/admin');
    expect(screen.getByText(/欢迎回来/)).toBeTruthy();
  });
});

describe('登录/注册切换', () => {
  it('登录页可切到注册表单', () => {
    localStorage.clear();
    render(
      <ThemeProvider>
        <AuthProvider client={makeClient()}>
          <MemoryRouter initialEntries={['/login']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    );
    fireEvent.click(screen.getByTestId('to-register'));
    expect(screen.getByTestId('register-btn')).toBeTruthy();
    expect(screen.getByTestId('reg-username')).toBeTruthy();
  });
});
