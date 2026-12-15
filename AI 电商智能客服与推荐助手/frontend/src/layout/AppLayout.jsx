// 鉴权后的应用外壳：品牌页头（角色化）+ 侧边导航（图标+按角色过滤）+ 内容区。
import React, { useMemo } from 'react';
import { Avatar, Button, Dropdown, Layout, Menu, Space, Tag, theme } from 'antd';
import { LogoutOutlined, MoonOutlined, SunOutlined, UserOutlined } from '@ant-design/icons';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { menuForRole, metaForRole } from '../config/nav.js';
import { useAuth } from '../state/auth.jsx';
import { useTheme } from '../theme/ThemeProvider.jsx';

const { Header, Sider, Content } = Layout;

const ROLE_COLORS = { customer: 'blue', agent: 'green', admin: 'gold' };

export function AppLayout() {
  const { user, logout } = useAuth();
  const { dark, toggle } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const { token } = theme.useToken();

  const role = user ? user.role : 'customer';
  const menuItems = useMemo(
    () => menuForRole(role).map((m) => ({ key: m.key, icon: m.icon ? <m.icon /> : null, label: m.label })),
    [role]
  );
  const meta = metaForRole(role);

  const userMenu = {
    items: [
      {
        key: 'logout',
        icon: <LogoutOutlined />,
        label: '退出登录',
        onClick: () => { logout(); navigate('/login'); },
      },
    ],
  };

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header className="app-header">
        <div className="app-brand">
          <div className="app-logo">AI</div>
          <div className="app-brand-text">
            <div className="app-title">AI 电商智能客服与推荐助手</div>
            <div className="app-subtitle">{meta.tagline}</div>
          </div>
        </div>
        <Space size={12}>
          <Button
            size="small"
            ghost
            icon={dark ? <SunOutlined /> : <MoonOutlined />}
            onClick={toggle}
          >
            {dark ? '亮色' : '暗色'}
          </Button>
          <Dropdown menu={userMenu} placement="bottomRight">
            <div className="app-user">
              <Avatar size={28} icon={<UserOutlined />} style={{ background: token.colorPrimaryBg, color: token.colorPrimary }} />
              <div className="app-user-meta">
                <span className="app-username">{user ? user.username : ''}</span>
                {user && <Tag color={ROLE_COLORS[role]} className="app-role-tag">{meta.label}</Tag>}
              </div>
            </div>
          </Dropdown>
        </Space>
      </Header>
      <Layout>
        <Sider width={208} theme="light" className="app-sider">
          <Menu
            mode="inline"
            selectedKeys={[location.pathname]}
            items={menuItems}
            onClick={({ key }) => navigate(key)}
            style={{ height: '100%', borderRight: 0, paddingTop: 8 }}
          />
        </Sider>
        <Content className="app-content">
          <div className="app-content-inner">
            <Outlet />
          </div>
        </Content>
      </Layout>
    </Layout>
  );
}
