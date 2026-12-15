// 公式渲染测试：行内 / 块级 / 非法降级 / 混排 / 转义 / 未闭合 / 空文本。
import { describe, it, expect } from 'vitest';

import { renderFormula, extractFormulas, escapeHtml, renderFormulaToHtml } from '../src/chat/formula.js';


describe('renderFormula 公式渲染', () => {
  it('行内 $x^2$ 渲染无原始 $', () => {
    const html = renderFormula('$x^2$');
    expect(html).not.toContain('$x^2$'); // 无原始源码
    expect(html).toContain('katex');     // KaTeX 渲染
  });

  it('块级 $$...$$ 居中（displayMode）', () => {
    const html = renderFormula('$$x^2$$');
    expect(html).toContain('katex-display');
  });

  it('非法命令降级不白屏', () => {
    expect(() => renderFormula('$\\unknown$')).not.toThrow();
    const html = renderFormula('$\\unknown$');
    expect(html).toContain('<code>');  // 降级 <code>
    expect(html).toContain('unknown'); // 原文保留
  });

  it('混排 **$x$** 公式不被吃', () => {
    const html = renderFormula('**$x$**');
    expect(html).toContain('<strong>'); // 加粗保留
    expect(html).toContain('katex');    // 公式仍在
    expect(html).not.toContain('$x$');
  });

  it('转义 <script> 不执行', () => {
    const html = renderFormula('<script>alert(1)</script>');
    expect(html).not.toContain('<script>');
    expect(html).toContain('&lt;script&gt;');
  });

  it('未闭合定界符当普通文本', () => {
    const html = renderFormula('价格 $100');
    expect(html).toContain('$100');
  });

  it('空文本返回空', () => {
    expect(renderFormula('')).toBe('');
  });
});


describe('工具函数', () => {
  it('extractFormulas 提取块级+行内', () => {
    const { text, formulas } = extractFormulas('$$a$$ 和 $b$');
    expect(formulas).toHaveLength(2);
    expect(formulas[0]).toEqual({ content: 'a', displayMode: true });
    expect(formulas[1]).toEqual({ content: 'b', displayMode: false });
    expect(text).toBe('@@F0@@ 和 @@F1@@');
  });

  it('escapeHtml 转义 HTML', () => {
    expect(escapeHtml('<b>&"')).toBe('&lt;b&gt;&amp;&quot;');
  });

  it('renderFormulaToHtml 非法公式降级 <code>', () => {
    const html = renderFormulaToHtml('\\unknown', false);
    expect(html).toContain('<code>');
  });
});
