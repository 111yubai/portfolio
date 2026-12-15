// 设计 token 校验：缺失/非法（颜色格式错）→ 回退默认 + 告警，不白屏。
import { colors } from './tokens.js';

const COLOR_RE = /^#[0-9a-fA-F]{6}$/;

export function validateTokens(overrides = {}) {
  const warnings = [];
  const result = {};
  for (const [key, defaultValue] of Object.entries(colors)) {
    const v = overrides[key];
    if (v === undefined || v === null) {
      warnings.push(`token 缺失: colors.${key}，回退默认 ${defaultValue}`);
      result[key] = defaultValue;
    } else if (typeof v !== 'string' || !COLOR_RE.test(v)) {
      warnings.push(`token 非法: colors.${key}=${JSON.stringify(v)}，回退默认 ${defaultValue}`);
      result[key] = defaultValue;
    } else {
      result[key] = v;
    }
  }
  return { colors: result, warnings };
}
