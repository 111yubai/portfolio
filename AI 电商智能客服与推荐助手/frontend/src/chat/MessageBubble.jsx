// 单条消息：user 右 / assistant 左 / tool 占位 chip / card 富卡片 / error 带重试。
import React from 'react';
import { Button, Tag } from 'antd';
import { LOGISTICS_STATUS, ORDER_STATUS, colorOf, labelOf } from '../config/status.js';
import { TOOL_NAMES } from '../config/labels.js';

function ToolCard({ tool, result }) {
  if (tool === 'recommend_product') {
    const items = (result && result.items) || [];
    return (
      <div className="msg msg-card" data-testid="msg-card">
        <div style={{ fontWeight: 600, marginBottom: 4 }}>🛒 推荐商品</div>
        {items.map((p) => (
          <div key={p.id} className="card-item">
            {p.name} · ¥{p.price}
            {p.reason ? <div style={{ color: '#888', fontSize: 12 }}>{p.reason}</div> : null}
          </div>
        ))}
      </div>
    );
  }
  if (tool === 'query_order' && result && result.order) {
    const o = result.order;
    return (
      <div className="msg msg-card" data-testid="msg-card">
        <div style={{ fontWeight: 600, marginBottom: 4 }}>
          📦 订单 {o.id}（<Tag color={colorOf(ORDER_STATUS, o.state)} style={{ marginInlineEnd: 0 }}>{labelOf(ORDER_STATUS, o.state)}</Tag>）
        </div>
        <div>
          物流：
          {o.logistics && o.logistics.latest
            ? <Tag color={colorOf(LOGISTICS_STATUS, o.logistics.latest)}>{labelOf(LOGISTICS_STATUS, o.logistics.latest)}</Tag>
            : '—'}
        </div>
        {o.logistics && o.logistics.tracking_no ? <div>运单号：{o.logistics.tracking_no}</div> : null}
      </div>
    );
  }
  return (
    <div className="msg msg-card" data-testid="msg-card">
      <Tag color="processing">🔧 {TOOL_NAMES[tool] || tool}</Tag>
    </div>
  );
}

export function MessageBubble({ message, onRetry }) {
  if (message.role === 'user') {
    return <div className="msg msg-user" data-testid="msg-user">{message.content}</div>;
  }
  if (message.role === 'assistant') {
    return <div className="msg msg-assistant" data-testid="msg-assistant">{message.content}</div>;
  }
  if (message.role === 'card') {
    return <ToolCard tool={message.tool} result={message.result} />;
  }
  if (message.role === 'tool') {
    return (
      <div className="msg msg-tool" data-testid="msg-tool">
        <Tag color="processing">🔧 {message.content}</Tag>
      </div>
    );
  }
  if (message.role === 'error') {
    return (
      <div className="msg msg-error" data-testid="msg-error">
        <span>{message.content}</span>
        {onRetry && <Button size="small" data-testid="retry-btn" onClick={() => onRetry(message)}>重试</Button>}
      </div>
    );
  }
  return null;
}
