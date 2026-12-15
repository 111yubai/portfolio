// ConfigProvider theme token（与 tokens.js 一一对应，改一处全站生效）。
import { colors, radius } from './tokens.js';

export function buildThemeTokens(dark = false) {
  return {
    token: {
      colorPrimary: colors.primary,
      colorSuccess: colors.success,
      colorWarning: colors.warning,
      colorError: colors.error,
      colorInfo: colors.info,
      colorText: dark ? '#f1f5f9' : colors.text,
      colorTextSecondary: colors.textSecondary,
      colorBorder: colors.border,
      colorBgLayout: colors.background,
      borderRadius: radius.control,
      borderRadiusLG: radius.card,
    },
  };
}
