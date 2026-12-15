// 设计 token 集中定义（唯一来源）。全前端引用本文件，禁止硬编码色值/字号。
export const colors = {
  primary: '#002147',       // 品牌主色
  success: '#2c6e49',
  warning: '#f59e0b',
  error: '#dc2626',
  info: '#0d7377',
  text: '#1f2937',          // 正文
  textSecondary: '#64748b', // 次要
  border: '#e2e8f0',
  background: '#f8fafc',
};

// 数据可视化色板（与模板 46 ECharts 共用同一份，禁止 UI 与图表维护两套颜色）
export const chartPalette = ['#002147', '#0d7377', '#2c6e49'];

export const fontSizes = { xs: 12, sm: 14, md: 16, lg: 20, xl: 24 };

// 间距阶梯（4 的倍数）
export const spacing = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };

// 圆角：控件 / 卡片
export const radius = { control: 4, card: 8 };

// 响应式断点
export const breakpoints = { sm: 576, md: 768, lg: 992, xl: 1200 };
