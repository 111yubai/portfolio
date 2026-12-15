// 鉴权状态管理：token/user 落 localStorage + 单例 ApiClient + login/logout/refresh/breakglass。
// 全站唯一数据源（模板 8/35），页面不各自维护登录态。
import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { createClient, TOKEN_KEY } from '../api/client.mjs';

const USER_KEY = 'user';
const REFRESH_KEY = 'refresh_token';
const AuthContext = createContext(null);

export function AuthProvider({ children, client }) {
  const [token, setToken] = useState(() => {
    try {
      return localStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  });
  const [refreshToken, setRefreshToken] = useState(() => {
    try {
      return localStorage.getItem(REFRESH_KEY);
    } catch {
      return null;
    }
  });
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    } catch {
      return null;
    }
  });

  const logout = useCallback(() => {
    try {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(REFRESH_KEY);
      localStorage.removeItem(USER_KEY);
    } catch {
      /* ignore */
    }
    setToken(null);
    setRefreshToken(null);
    setUser(null);
  }, []);

  // 单例 ApiClient：401 自动登出（错误统一分发见 client.mjs）
  const api = useMemo(() => client || createClient({ onUnauthorized: logout }), [client, logout]);

  const login = useCallback(async (username, password) => {
    const data = await api.request('POST', '/auth/login', null, { username, password });
    try {
      localStorage.setItem(TOKEN_KEY, data.access_token);
      localStorage.setItem(REFRESH_KEY, data.refresh_token);
      localStorage.setItem(USER_KEY, JSON.stringify(data.user));
    } catch {
      /* ignore */
    }
    setToken(data.access_token);
    setRefreshToken(data.refresh_token);
    setUser(data.user);
    return data;
  }, [api]);

  // 刷新 access token（refresh 7d）；失败则登出
  const refresh = useCallback(async () => {
    try {
      const data = await api.request('POST', '/auth/refresh', null, { refresh_token: refreshToken });
      localStorage.setItem(TOKEN_KEY, data.access_token);
      setToken(data.access_token);
      return true;
    } catch {
      logout();
      return false;
    }
  }, [api, refreshToken, logout]);

  const value = useMemo(
    () => ({ user, token, refreshToken, isAuthed: !!token, login, logout, refresh, client: api }),
    [user, token, refreshToken, login, logout, refresh, api]
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth 必须在 AuthProvider 内使用');
  return ctx;
}
