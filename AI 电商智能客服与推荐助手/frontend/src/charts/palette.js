// 数据可视化色板：与设计系统 tokens.js 同源，禁止维护两套颜色。
import { chartPalette } from '../theme/tokens.js';

export function buildChartOption(extra = {}) {
  return { color: [...chartPalette], ...extra };
}
