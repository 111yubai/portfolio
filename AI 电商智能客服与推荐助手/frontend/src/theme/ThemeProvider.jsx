// 顶层主题注入：ConfigProvider + theme token + 暗色切换。禁止散写 CSS 覆盖。
import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { ConfigProvider, theme } from 'antd';
import { buildThemeTokens } from './antdTheme.js';

const ThemeContext = createContext({ dark: false, toggle: () => {} });

export function useTheme() {
  return useContext(ThemeContext);
}

export function ThemeProvider({ children, defaultDark = false }) {
  const [dark, setDark] = useState(defaultDark);
  const antdTheme = useMemo(() => ({
    ...buildThemeTokens(dark),
    algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
  }), [dark]);

  // 同步到 DOM，供 CSS 用 [data-theme="dark"] 覆盖写死的浅色样式
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
  }, [dark]);

  const ctx = useMemo(() => ({ dark, toggle: () => setDark((d) => !d) }), [dark]);
  return (
    <ThemeContext.Provider value={ctx}>
      <ConfigProvider theme={antdTheme}>{children}</ConfigProvider>
    </ThemeContext.Provider>
  );
}
