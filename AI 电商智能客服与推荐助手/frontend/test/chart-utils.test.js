// 图表工具测试：色板 / tooltip formatter / 轴样式。
import { describe, it, expect } from 'vitest';

import { PALETTE, AXIS_TEXT_COLOR, AXIS_FONT_SIZE, formatTooltip, axisStyle } from '../src/charts/chart-utils.js';


describe('色板', () => {
  it('取设计系统 hex，非默认配色', () => {
    expect(PALETTE).toEqual(['#002147', '#0d7377', '#2c6e49']);
  });
});


describe('formatTooltip', () => {
  it('数值保留 2 位小数', () => {
    expect(formatTooltip([{ name: '销量', value: 3.14159 }])).toBe('销量: 3.14');
  });

  it('百分比加 %', () => {
    expect(formatTooltip([{ name: '数码', value: 50, percent: 50 }])).toBe('数码: 50.00 (50%)');
  });

  it('null/NaN 显示 —', () => {
    expect(formatTooltip([{ name: 'x', value: null }])).toBe('x: —');
    expect(formatTooltip([{ name: 'x', value: NaN }])).toBe('x: —');
  });

  it('多系列用换行连接', () => {
    expect(formatTooltip([{ name: 'a', value: 1 }, { name: 'b', value: 2 }])).toBe('a: 1.00<br/>b: 2.00');
  });
});


describe('axisStyle', () => {
  it('轴文字/网格线颜色字号统一', () => {
    const s = axisStyle();
    expect(s.axisLabel).toEqual({ color: AXIS_TEXT_COLOR, fontSize: AXIS_FONT_SIZE });
    expect(s.splitLine.lineStyle.color).toBe(AXIS_TEXT_COLOR);
    expect(AXIS_TEXT_COLOR).toBe('#94a3b8');
    expect(AXIS_FONT_SIZE).toBe(11);
  });
});
