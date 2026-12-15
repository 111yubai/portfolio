// 图表 option 构建测试：series 数 / 色板 / 轴样式。
import { describe, it, expect } from 'vitest';

import { buildBarOption, buildLineOption, buildPieOption } from '../src/charts/options.js';
import { PALETTE } from '../src/charts/chart-utils.js';


const data = [{ name: 'A', value: 10 }, { name: 'B', value: 20 }];


describe('buildBarOption / buildLineOption', () => {
  it('series 数为 1，色板对齐', () => {
    for (const build of [buildBarOption, buildLineOption]) {
      const opt = build(data);
      expect(opt.series).toHaveLength(1);
      expect(opt.color).toEqual(PALETTE);
      expect(opt.xAxis.data).toEqual(['A', 'B']);
    }
  });

  it('柱状/折线类型正确', () => {
    expect(buildBarOption(data).series[0].type).toBe('bar');
    expect(buildLineOption(data).series[0].type).toBe('line');
  });
});


describe('buildPieOption', () => {
  it('饼图 data 原样传入，色板对齐', () => {
    const opt = buildPieOption(data);
    expect(opt.series[0].type).toBe('pie');
    expect(opt.series[0].data).toEqual(data);
    expect(opt.color).toEqual(PALETTE);
  });
});
