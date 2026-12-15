// 图表 option 构建：柱状图 / 折线图 / 饼图，色板与轴样式统一。
import { PALETTE, axisStyle, formatTooltip } from './chart-utils.js';


function baseAxis() {
  return {
    color: PALETTE,
    tooltip: { trigger: 'axis', formatter: formatTooltip },
  };
}


// 柱状图 / 折线图：data = [{ name, value }]
export function buildBarOption(data) {
  return {
    ...baseAxis(),
    xAxis: { type: 'category', data: data.map((d) => d.name), ...axisStyle() },
    yAxis: { type: 'value', ...axisStyle() },
    series: [{ type: 'bar', data: data.map((d) => d.value) }],
  };
}


export function buildLineOption(data) {
  return {
    ...baseAxis(),
    xAxis: { type: 'category', data: data.map((d) => d.name), ...axisStyle() },
    yAxis: { type: 'value', ...axisStyle() },
    series: [{ type: 'line', data: data.map((d) => d.value) }],
  };
}


// 饼图：data = [{ name, value }]
export function buildPieOption(data) {
  return {
    color: PALETTE,
    tooltip: { trigger: 'item', formatter: formatTooltip },
    series: [{ type: 'pie', radius: '60%', data }],
  };
}
