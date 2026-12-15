// 会话空态：新会话展示欢迎语 + 按角色给出示例提问（点击即发送），避免「只有输入框」的冷清感。
import React from 'react';
import { Button } from 'antd';
import { CommentOutlined } from '@ant-design/icons';

const GREETING = {
  customer: { title: '你好，我是你的导购助手', sub: '可以帮你推荐商品、查订单、处理售后' },
  agent: { title: '客服工作台已就绪', sub: '可以查订单、处理工单、审批退款' },
  admin: { title: '管理助手已就绪', sub: '可以查库存、看数据、管理商品' },
};

const SUGGESTIONS = {
  customer: [
    '帮我推荐一款蓝牙耳机',
    '查一下我的订单到哪了',
    '怎么申请退款？',
    '有什么零食推荐？',
  ],
  agent: [
    '查看待处理的退款工单',
    '查一下订单 SF123456 的物流',
    '帮我处理退货工单',
  ],
  admin: [
    '查看商品库存情况',
    '分析最近的商品评价',
    '查看 LLM 调用成本',
  ],
};

export function ChatEmpty({ role, onPick }) {
  const greet = GREETING[role] || GREETING.customer;
  const items = SUGGESTIONS[role] || SUGGESTIONS.customer;
  return (
    <div className="chat-empty" data-testid="chat-empty">
      <div className="chat-empty-icon"><CommentOutlined /></div>
      <div className="chat-empty-title">{greet.title}</div>
      <div className="chat-empty-sub">{greet.sub}</div>
      <div className="chat-empty-chips">
        {items.map((s) => (
          <Button key={s} className="chat-empty-chip" onClick={() => onPick(s)}>{s}</Button>
        ))}
      </div>
    </div>
  );
}
