// 路由表：/login 公开，其余包在鉴权布局内；各页面按角色守卫（与 config/nav.js 白名单一致）。
import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './state/auth.jsx';
import { AppLayout } from './layout/AppLayout.jsx';
import { LoginPage } from './pages/LoginPage.jsx';
import { HomePage } from './pages/HomePage.jsx';
import { ChatPage } from './pages/ChatPage.jsx';
import { ProductsPage } from './pages/ProductsPage.jsx';
import { TicketsPage } from './pages/TicketsPage.jsx';
import { AdminPage } from './pages/AdminPage.jsx';
import { OpsPage } from './pages/OpsPage.jsx';
import { OrdersPage } from './pages/OrdersPage.jsx';
import { CartPage } from './pages/CartPage.jsx';
import { RecommendPage } from './pages/RecommendPage.jsx';
import { VisionPage } from './pages/VisionPage.jsx';
import { KnowledgePage } from './pages/KnowledgePage.jsx';
import { WarningsPage } from './pages/WarningsPage.jsx';
import { ConfigPage } from './pages/ConfigPage.jsx';

function RequireAuth({ children }) {
  const { isAuthed } = useAuth();
  return isAuthed ? children : <Navigate to="/login" replace />;
}

// 角色守卫：未授权角色访问 → 回首页（后端 RBAC 是最后防线，这里是前端体验）
function RequireRole({ roles, children }) {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) {
    return <Navigate to="/" replace />;
  }
  return children;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/" element={<HomePage />} />
        <Route path="/chat" element={<RequireRole roles={['customer', 'agent']}><ChatPage /></RequireRole>} />
        <Route path="/recommend" element={<RequireRole roles={['customer']}><RecommendPage /></RequireRole>} />
        <Route path="/products" element={<RequireRole roles={['customer']}><ProductsPage /></RequireRole>} />
        <Route path="/cart" element={<RequireRole roles={['customer']}><CartPage /></RequireRole>} />
        <Route path="/orders" element={<RequireRole roles={['customer']}><OrdersPage /></RequireRole>} />
        <Route path="/tickets" element={<RequireRole roles={['agent', 'admin']}><TicketsPage /></RequireRole>} />
        <Route path="/admin" element={<RequireRole roles={['admin']}><AdminPage /></RequireRole>} />
        <Route path="/admin/ops" element={<RequireRole roles={['admin']}><OpsPage /></RequireRole>} />
        <Route path="/knowledge" element={<RequireRole roles={['admin']}><KnowledgePage /></RequireRole>} />
        <Route path="/warnings" element={<RequireRole roles={['admin']}><WarningsPage /></RequireRole>} />
        <Route path="/config" element={<RequireRole roles={['admin']}><ConfigPage /></RequireRole>} />
        <Route path="/vision" element={<RequireRole roles={['agent', 'admin']}><VisionPage /></RequireRole>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
