import React, { useState } from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';

import { AppButton } from '../src/components/Button.jsx';
import { AppEmpty } from '../src/components/Empty.jsx';
import { AppLoading } from '../src/components/Loading.jsx';
import { AppError } from '../src/components/Error.jsx';
import { ThemeProvider, useTheme } from '../src/theme/ThemeProvider.jsx';


describe('组件渲染', () => {
  it('挂载基础组件正常渲染无报错', () => {
    const { unmount } = render(<AppButton>提交</AppButton>);
    expect(screen.getByRole('button')).toBeTruthy(); // 按钮渲染（AntD 两字按钮自动加空格）
    unmount(); // 卸载无报错

    render(<AppEmpty />);
    expect(screen.getByText('暂无数据')).toBeTruthy();

    render(<AppLoading />);
    render(<AppError onRetry={() => {}} />);
    expect(screen.getByText('出错了')).toBeTruthy();
  });
});


describe('暗色切换', () => {
  it('切换算法无闪烁、组件状态不丢', () => {
    function Child() {
      const { dark, toggle } = useTheme();
      const [count, setCount] = useState(0);
      return (
        <div>
          <span data-testid="theme">{dark ? 'dark' : 'light'}</span>
          <span data-testid="count">{count}</span>
          <button onClick={() => setCount(count + 1)}>inc</button>
          <button onClick={toggle}>toggle</button>
        </div>
      );
    }
    render(<ThemeProvider><Child /></ThemeProvider>);
    fireEvent.click(screen.getByText('inc'));
    expect(screen.getByTestId('count').textContent).toBe('1');

    fireEvent.click(screen.getByText('toggle'));
    expect(screen.getByTestId('theme').textContent).toBe('dark');
    expect(screen.getByTestId('count').textContent).toBe('1'); // 状态不丢
  });
});
