import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { colors, chartPalette, fontSizes, spacing, radius, breakpoints } from '../src/theme/tokens.js';
import { buildThemeTokens } from '../src/theme/antdTheme.js';
import { validateTokens } from '../src/theme/validate.js';
import { buildChartOption } from '../src/charts/palette.js';

const here = dirname(fileURLToPath(import.meta.url));

describe('设计 token 集中定义', () => {
  it('颜色/字号/间距/圆角/断点值正确', () => {
    expect(colors.primary).toBe('#002147');
    expect(colors.success).toBe('#2c6e49');
    expect(colors.warning).toBe('#f59e0b');
    expect(colors.error).toBe('#dc2626');
    expect(colors.info).toBe('#0d7377');
    expect(colors.text).toBe('#1f2937');
    expect(colors.textSecondary).toBe('#64748b');
    expect(colors.border).toBe('#e2e8f0');
    expect(colors.background).toBe('#f8fafc');
    expect(fontSizes).toEqual({ xs: 12, sm: 14, md: 16, lg: 20, xl: 24 });
    expect(spacing).toEqual({ xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 });
    expect(radius).toEqual({ control: 4, card: 8 });
    expect(breakpoints).toEqual({ sm: 576, md: 768, lg: 992, xl: 1200 });
  });
});

describe('主题注入', () => {
  it('改主色 token 全站组件跟随', () => {
    const t = buildThemeTokens();
    expect(t.token.colorPrimary).toBe(colors.primary);
    expect(t.token.colorError).toBe(colors.error);
    expect(t.token.borderRadius).toBe(radius.control);
    expect(t.token.borderRadiusLG).toBe(radius.card);
  });
});

describe('色板同源', () => {
  it('图表色板与设计系统同一份', () => {
    expect(chartPalette).toEqual(['#002147', '#0d7377', '#2c6e49']);
    expect(buildChartOption().color).toEqual(chartPalette);
  });
});

describe('暗色切换', () => {
  it('暗色 text 与亮色不同', () => {
    expect(buildThemeTokens(true).token.colorText).not.toBe(buildThemeTokens(false).token.colorText);
  });
});

describe('token 校验', () => {
  it('缺失 → 回退默认 + 告警', () => {
    const r = validateTokens({});
    expect(r.colors.primary).toBe('#002147');
    expect(r.warnings.length).toBeGreaterThan(0);
  });
  it('非法颜色格式 → 回退默认', () => {
    const r = validateTokens({ primary: 'not-a-color' });
    expect(r.colors.primary).toBe('#002147');
    expect(r.warnings.some((w) => w.includes('primary'))).toBe(true);
  });
  it('合法覆盖 → 生效', () => {
    expect(validateTokens({ primary: '#123456' }).colors.primary).toBe('#123456');
  });
});

describe('按需引入', () => {
  it('组件不整包导入 antd（树摇可裁剪）', () => {
    for (const f of ['Button', 'Form', 'Table', 'Empty', 'Loading', 'Error']) {
      const src = readFileSync(resolve(here, `../src/components/${f}.jsx`), 'utf8');
      expect(src).not.toMatch(/import\s+antd\s+from\s+['"]antd['"]/);
      expect(src).not.toMatch(/import\s+\*\s+as\s+antd/);
    }
  });
});
