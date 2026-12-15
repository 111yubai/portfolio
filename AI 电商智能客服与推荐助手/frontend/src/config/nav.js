// 角色 → 可见菜单/路由（对齐功能设计文档第 6 段页面清单 + persona 工具白名单）。
// 图标由 AppLayout 渲染；ROLE_META 提供页头/空态的角色化文案。
import {
  AlertOutlined,
  AppstoreOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  GiftOutlined,
  HomeOutlined,
  ProfileOutlined,
  SettingOutlined,
  ShoppingCartOutlined,
} from '@ant-design/icons';

export const ROLE_META = {
  customer: {
    label: '客户',
    tagline: '逛商品 · 找推荐 · 问客服',
    homeTitle: '欢迎回来',
  },
  agent: {
    label: '客服',
    tagline: '工单处理 · 智能客服 · 多模态识别',
    homeTitle: '客服工作台',
  },
  admin: {
    label: '管理员',
    tagline: '运营总览 · 商品知识库 · 系统配置',
    homeTitle: '运营总览',
  },
};

export const ROLE_MENUS = {
  customer: [
    { key: '/', label: '首页', icon: HomeOutlined },
    { key: '/chat', label: '智能客服', icon: CommentOutlined },
    { key: '/recommend', label: '推荐', icon: GiftOutlined },
    { key: '/products', label: '商品', icon: AppstoreOutlined },
    { key: '/cart', label: '购物车', icon: ShoppingCartOutlined },
    { key: '/orders', label: '我的订单', icon: ProfileOutlined },
  ],
  agent: [
    { key: '/', label: '工作台', icon: DashboardOutlined },
    { key: '/chat', label: '智能客服', icon: CommentOutlined },
    { key: '/tickets', label: '工单工作台', icon: ProfileOutlined },
    { key: '/vision', label: '多模态识别', icon: FileSearchOutlined },
  ],
  admin: [
    { key: '/', label: '概览', icon: DashboardOutlined },
    { key: '/admin', label: '商品管理', icon: AppstoreOutlined },
    { key: '/admin/ops', label: '运营数据', icon: DashboardOutlined },
    { key: '/knowledge', label: '知识库', icon: DatabaseOutlined },
    { key: '/warnings', label: '预警', icon: AlertOutlined },
    { key: '/config', label: '配置', icon: SettingOutlined },
    { key: '/tickets', label: '工单工作台', icon: ProfileOutlined },
    { key: '/vision', label: '多模态识别', icon: FileSearchOutlined },
  ],
};

export function menuForRole(role) {
  return ROLE_MENUS[role] || ROLE_MENUS.customer;
}

export function metaForRole(role) {
  return ROLE_META[role] || ROLE_META.customer;
}

export function canAccess(role, path) {
  return menuForRole(role).some((m) => m.key === path);
}
