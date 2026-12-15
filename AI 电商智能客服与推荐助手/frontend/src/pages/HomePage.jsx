// 首页：按角色呈现不同工作台（客户商城 / 客服工单 / 管理员运营）。
import React, { useCallback, useEffect, useState } from 'react';
import { Card, Col, Row, Statistic, Tag } from 'antd';
import { ArrowRightOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { menuForRole, metaForRole } from '../config/nav.js';
import { useAuth } from '../state/auth.jsx';

const PAGE_DESC = {
  '/chat': '与 AI 客服流式对话，支持工具调用与人工审批。',
  '/recommend': '按需求智能推荐商品，附理由与剔除项。',
  '/products': '浏览商品、加入购物车、查看评价。',
  '/cart': '管理购物车，调整数量。',
  '/orders': '查看订单与物流，发起退款。',
  '/tickets': '售后工单队列，审批退款 / 转人工。',
  '/vision': '上传图片 / PDF，OCR → VLM 降级识别。',
  '/admin': '商品 CRUD 与 CSV 导入导出。',
  '/admin/ops': '统计图表与运维操作（提权 / 评价分析）。',
  '/knowledge': '知识库条目与 LLM 调用审计。',
  '/warnings': '库存 / 差评 / 退款率预警与处理。',
  '/config': '模型 / Prompt 配置版本管理与回滚。',
};

export function HomePage() {
  const { user, client } = useAuth();
  const navigate = useNavigate();
  const role = user ? user.role : 'customer';
  const meta = metaForRole(role);
  const entries = menuForRole(role).filter((m) => m.key !== '/');
  const [stats, setStats] = useState([]);

  const loadStats = useCallback(async () => {
    try {
      if (role === 'customer') {
        const [p, o] = await Promise.all([
          client.request('GET', '/products', { page: 1, page_size: 1 }).catch(() => null),
          client.request('GET', '/orders', { page: 1, page_size: 1 }).catch(() => null),
        ]);
        setStats([
          { title: '在售商品', value: (p && p.total) ?? 0 },
          { title: '我的订单', value: (o && o.total) ?? 0 },
        ]);
      } else if (role === 'agent') {
        const t = await client.request('GET', '/tickets', { page: 1, page_size: 100 }).catch(() => null);
        const items = (t && t.items) || [];
        setStats([
          { title: '待处理工单', value: items.filter((x) => x.status === 'open').length },
          { title: '工单总数', value: items.length },
        ]);
      } else {
        const [p, t] = await Promise.all([
          client.request('GET', '/products', { page: 1, page_size: 1 }).catch(() => null),
          client.request('GET', '/tickets', { page: 1, page_size: 100 }).catch(() => null),
        ]);
        const items = (t && t.items) || [];
        setStats([
          { title: '在售商品', value: (p && p.total) ?? 0 },
          { title: '待处理工单', value: items.filter((x) => x.status === 'open').length },
        ]);
      }
    } catch {
      /* 首页统计失败不阻塞 */
    }
  }, [client, role]);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  return (
    <div className="home-page">
      <div className="home-hero">
        <div>
          <h1 className="home-hero-title">{meta.homeTitle}</h1>
          <p className="home-hero-sub">AI 电商智能客服与推荐助手 · {meta.tagline}</p>
        </div>
        <Tag className="home-role-badge" color="blue">{meta.label}</Tag>
      </div>

      {stats.length > 0 && (
        <Row gutter={16} className="home-stats">
          {stats.map((s) => (
            <Col span={6} key={s.title}>
              <Card size="small">
                <Statistic title={s.title} value={s.value} />
              </Card>
            </Col>
          ))}
        </Row>
      )}

      <Row gutter={16}>
        {entries.map((m) => (
          <Col span={8} key={m.key} style={{ marginBottom: 16 }}>
            <Card hoverable className="home-card" onClick={() => navigate(m.key)}>
              <div className="home-card-head">
                {m.icon ? <m.icon className="home-card-icon" /> : null}
                <span className="home-card-title">{m.label}</span>
              </div>
              <p className="home-card-desc">{PAGE_DESC[m.key] || ''}</p>
              <span className="home-card-link">进入 <ArrowRightOutlined /></span>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}
