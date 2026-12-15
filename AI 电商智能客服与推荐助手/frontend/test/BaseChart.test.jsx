// 图表基础组件测试：生命周期 / loading / 空态 / 数据更新 / 响应式 / 卸载清理。
import React from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, act } from '@testing-library/react';

const { chartInstance, echartsMock } = vi.hoisted(() => {
  const chartInstance = {
    setOption: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
    showLoading: vi.fn(),
    hideLoading: vi.fn(),
  };
  return { chartInstance, echartsMock: { init: vi.fn(() => chartInstance) } };
});

vi.mock('../src/charts/echarts-setup.js', () => ({ default: echartsMock }));

import { BaseChart } from '../src/charts/BaseChart.jsx';


class MockResizeObserver {
  constructor(cb) {
    this.cb = cb;
    MockResizeObserver.instances.push(this);
  }
  observe() {}
  disconnect() { this.disconnected = true; }
  trigger() { this.cb(); }
}
MockResizeObserver.instances = [];


let width = 100;
Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
  configurable: true,
  get() { return width; },
});


beforeEach(() => {
  vi.clearAllMocks();
  MockResizeObserver.instances = [];
  globalThis.ResizeObserver = MockResizeObserver;
  width = 100;
});


const option = { xAxis: {}, yAxis: {}, series: [{ type: 'bar', data: [1, 2] }] };


describe('BaseChart 生命周期', () => {
  it('正常渲染：init + setOption，series 一致', () => {
    render(<BaseChart option={option} />);
    expect(echartsMock.init).toHaveBeenCalledTimes(1);
    expect(chartInstance.setOption).toHaveBeenCalledWith(option, { notMerge: true });
    expect(screen.getByTestId('chart')).toBeTruthy();
  });

  it('空数据：显示空态，不 init', () => {
    render(<BaseChart empty />);
    expect(screen.getByTestId('chart-empty').textContent).toBe('暂无数据');
    expect(echartsMock.init).not.toHaveBeenCalled();
  });

  it('接口报错：显示错误文案，不白屏', () => {
    render(<BaseChart error="加载失败" />);
    expect(screen.getByTestId('chart-error').textContent).toBe('加载失败');
  });

  it('加载态：showLoading / hideLoading', () => {
    const { rerender } = render(<BaseChart option={option} loading />);
    expect(chartInstance.showLoading).toHaveBeenCalledWith({ text: '加载中' });
    rerender(<BaseChart option={option} loading={false} />);
    expect(chartInstance.hideLoading).toHaveBeenCalled();
  });

  it('数据更新：setOption notMerge 二次调用', () => {
    const { rerender } = render(<BaseChart option={option} />);
    rerender(<BaseChart option={{ ...option, series: [{ type: 'bar', data: [3] }] }} />);
    expect(chartInstance.setOption).toHaveBeenCalledTimes(2);
    expect(chartInstance.setOption).toHaveBeenLastCalledWith(expect.anything(), { notMerge: true });
  });

  it('响应式：ResizeObserver 触发 resize', () => {
    render(<BaseChart option={option} />);
    act(() => { MockResizeObserver.instances[0].trigger(); });
    expect(chartInstance.resize).toHaveBeenCalled();
  });

  it('卸载清理：dispose 被调用', () => {
    const { unmount } = render(<BaseChart option={option} />);
    unmount();
    expect(chartInstance.dispose).toHaveBeenCalled();
    expect(MockResizeObserver.instances[0].disconnected).toBe(true); // 无监听残留
  });

  it('容器宽度 0 → 延迟 init，可见后 init', () => {
    width = 0;
    render(<BaseChart option={option} />);
    expect(echartsMock.init).not.toHaveBeenCalled(); // 宽度 0 不 init

    width = 100;
    act(() => { MockResizeObserver.instances[0].trigger(); });
    expect(echartsMock.init).toHaveBeenCalled(); // 可见后 init
  });
});
