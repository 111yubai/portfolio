// 图表工具：色板（与设计系统同源）、tooltip formatter、轴样式。
import { chartPalette } from '../theme/tokens.js';

// 色板一律取设计系统 hex 列表，禁止 ECharts 默认配色
export const PALETTE = chartPalette;

// 轴文字/网格线颜色统一
export const AXIS_TEXT_COLOR = '#94a3b8';
export const AXIS_FONT_SIZE = 11;


// tooltip 统一封装：数值保留 2 位小数、百分比加 %、null/NaN 显示 —
export function formatTooltip(params) {
  if (!Array.isArray(params)) params = [params];
  return params
    .map((p) => {
      const name = p.name ?? p.seriesName ?? '';
      const raw = p.value;
      let val;
      if (raw === null || raw === undefined || (typeof raw === 'number' && Number.isNaN(raw))) {
        val = '—';
      } else if (typeof raw === 'number') {
        val = raw.toFixed(2);
      } else {
        val = String(raw);
      }
      if (p.percent !== undefined && p.percent !== null) {
        val += ` (${p.percent}%)`;
      }
      return `${name}: ${val}`;
    })
    .join('<br/>');
}


// 坐标轴统一样式（文字/网格线颜色 #94a3b8、字号 11）
export function axisStyle() {
  return {
    axisLabel: { color: AXIS_TEXT_COLOR, fontSize: AXIS_FONT_SIZE },
    axisLine: { lineStyle: { color: AXIS_TEXT_COLOR } },
    splitLine: { lineStyle: { color: AXIS_TEXT_COLOR } },
  };
}
