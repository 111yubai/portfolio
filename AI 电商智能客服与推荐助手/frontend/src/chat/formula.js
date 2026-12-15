// 公式渲染：把文本里的 $...$ / $$...$$ 渲染成 KaTeX，混排 Markdown。
// 统一入口 renderFormula；先抽公式占位 → HTML 转义 → Markdown 解析 → 回填公式。
import katex from 'katex';
import 'katex/dist/katex.min.css';


// HTML 转义（防 XSS）
export function escapeHtml(text) {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}


// 提取公式：块级 $$...$$ 先，行内 $...$ 后，占位符替换。
export function extractFormulas(text) {
  const formulas = [];
  let i = 0;
  let out = text;
  out = out.replace(/\$\$([\s\S]+?)\$\$/g, (_m, content) => {
    const idx = i++;
    formulas.push({ content, displayMode: true });
    return `@@F${idx}@@`;
  });
  out = out.replace(/\$([^$\n]+?)\$/g, (_m, content) => {
    const idx = i++;
    formulas.push({ content, displayMode: false });
    return `@@F${idx}@@`;
  });
  return { text: out, formulas };
}


// 最小 Markdown：加粗 + 斜体（占位符 @@F0@@ 不受影响）。
export function parseMarkdown(text) {
  return text
    .replace(/\*\*([^*]+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*([^*\n]+?)\*(?!\*)/g, '$1<em>$2</em>');
}


// KaTeX 渲染：throwOnError:false；非法公式降级为 <code> 包裹原文。
export function renderFormulaToHtml(formula, displayMode) {
  const html = katex.renderToString(formula, { throwOnError: false, displayMode });
  // KaTeX 0.16 对非法命令用红色 #cc0000 渲染原文（不抛异常）→ 降级为 <code>
  if (html.includes('#cc0000')) {
    return `<code>${escapeHtml(formula)}</code>`;
  }
  return html;
}


// 统一入口：各处复用，禁止散落重复调用。
export function renderFormula(text) {
  if (!text) return '';
  const { text: withPlaceholders, formulas } = extractFormulas(text);
  let html = escapeHtml(withPlaceholders); // 先 HTML 转义（防 XSS）
  html = parseMarkdown(html);              // 再 Markdown 解析
  formulas.forEach((f, i) => {
    html = html.replace(`@@F${i}@@`, renderFormulaToHtml(f.content, f.displayMode));
  });
  return html;
}
