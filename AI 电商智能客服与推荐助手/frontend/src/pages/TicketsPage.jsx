// 工单工作台（agent/admin）：状态概览 + 工单队列 + 退款审批（批准/打回/放弃）+ 转人工。
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Card, Col, Descriptions, Drawer, Form, Input, Modal, Row, Space, Statistic, Tag, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { TICKET_TYPE } from '../config/labels.js';
import { useAuth } from '../state/auth.jsx';

const STATUS_META = {
  open: { label: '待处理', color: 'red' },
  processing: { label: '处理中', color: 'processing' },
  waiting_customer: { label: '待客户', color: 'orange' },
  resolved: { label: '已解决', color: 'green' },
  closed: { label: '已关闭', color: 'default' },
  rejected: { label: '已打回', color: 'default' },
};

export function TicketsPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // 正在审批的工单号
  const [detail, setDetail] = useState(null); // 详情抽屉
  const [replyTicket, setReplyTicket] = useState(null); // 回复弹窗
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.request('GET', '/tickets', { page: 1, page_size: 50 });
      setItems((data && data.items) || []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
  }, [load]);

  const counts = useMemo(() => {
    const c = { open: 0, processing: 0, resolved: 0, total: items.length };
    items.forEach((t) => { if (c[t.status] !== undefined) c[t.status] += 1; });
    return c;
  }, [items]);

  const openDetail = async (ticketId) => {
    try {
      const d = await client.request('GET', `/tickets/${ticketId}`);
      setDetail(d);
    } catch (e) {
      message.error((e && e.message) || '加载详情失败');
    }
  };

  const decide = async (ticketId, decision) => {
    setBusy(ticketId);
    try {
      await client.request('POST', `/tickets/${ticketId}/${decision}`, null, {});
      message.success({ approve: '已批准退款', reject: '已打回', abandon: '已放弃' }[decision] || '已处理');
      await load();
    } catch (e) {
      message.error((e && e.message) || '操作失败');
    } finally {
      setBusy(null);
    }
  };

  const escalate = async (ticketId) => {
    setBusy(ticketId);
    try {
      await client.request('POST', `/tickets/${ticketId}/escalate`, null, {});
      message.success('已升级');
      await load();
    } catch (e) {
      message.error((e && e.message) || '操作失败');
    } finally {
      setBusy(null);
    }
  };

  const submitReply = async (values) => {
    try {
      await client.request('POST', `/tickets/${replyTicket.ticket_id}/reply`, null, { content: values.content });
      message.success('已回复');
      setReplyTicket(null);
      form.resetFields();
    } catch (e) {
      message.error((e && e.message) || '回复失败');
    }
  };

  const columns = [
    { title: '工单号', dataIndex: 'ticket_id' },
    { title: '类型', dataIndex: 'type', render: (t) => TICKET_TYPE[t] || t },
    {
      title: '状态',
      dataIndex: 'status',
      render: (s) => {
        const m = STATUS_META[s] || { label: s, color: 'default' };
        return <Tag color={m.color}>{m.label}</Tag>;
      },
    },
    {
      title: '操作',
      render: (_, t) => (
        <Space>
          <Button size="small" onClick={() => openDetail(t.ticket_id)}>详情</Button>
          {t.status === 'open' && t.type === 'refund' && (
            <>
              <Button size="small" type="primary" loading={busy === t.ticket_id}
                      onClick={() => decide(t.ticket_id, 'approve')}>批准</Button>
              <Button size="small" danger loading={busy === t.ticket_id}
                      onClick={() => decide(t.ticket_id, 'reject')}>打回</Button>
            </>
          )}
          <Button size="small" onClick={() => setReplyTicket(t)}>回复</Button>
        </Space>
      ),
    },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  return (
    <div>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}><Card size="small"><Statistic title="待处理" value={counts.open} valueStyle={{ color: '#dc2626' }} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="处理中" value={counts.processing} valueStyle={{ color: '#1677ff' }} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="已解决" value={counts.resolved} valueStyle={{ color: '#2c6e49' }} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="工单总数" value={counts.total} /></Card></Col>
      </Row>

      <Card>
        {items.length === 0 ? <AppEmpty description="暂无工单" /> : <AppTable columns={columns} dataSource={items} rowKey="ticket_id" />}
      </Card>

      <Drawer title="工单详情" open={!!detail} onClose={() => setDetail(null)} width={400}>
        {detail && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="工单号">{detail.ticket_id}</Descriptions.Item>
            <Descriptions.Item label="类型">{TICKET_TYPE[detail.type] || detail.type}</Descriptions.Item>
            <Descriptions.Item label="状态">
              {(() => {
                const m = STATUS_META[detail.status] || { label: detail.status, color: 'default' };
                return <Tag color={m.color}>{m.label}</Tag>;
              })()}
            </Descriptions.Item>
            <Descriptions.Item label="原因">{detail.reason || '—'}</Descriptions.Item>
            <Descriptions.Item label="退款金额">
              {detail.refund_amount != null ? `¥${detail.refund_amount}` : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="处理结果">{detail.resolution || '—'}</Descriptions.Item>
          </Descriptions>
        )}
      </Drawer>

      <Modal
        title={`回复工单 ${replyTicket ? replyTicket.ticket_id : ''}`}
        open={!!replyTicket}
        onCancel={() => setReplyTicket(null)}
        onOk={() => form.submit()}
        okText="发送"
        cancelText="取消"
      >
        <Form form={form} layout="vertical" onFinish={submitReply}>
          <Form.Item name="content" label="回复内容" rules={[{ required: true, message: '请输入回复' }]}>
            <Input.TextArea rows={3} placeholder="回复内容" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
