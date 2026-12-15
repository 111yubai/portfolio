// 我的订单（customer）：列表 + 详情（物流）+ 发起退款（走审批门）。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Descriptions, Drawer, Form, Input, Modal, Space, Tag, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { LOGISTICS_STATUS, ORDER_STATUS, colorOf, labelOf } from '../config/status.js';
import { useAuth } from '../state/auth.jsx';

const REFUNDABLE = ['paid', 'shipped', 'delivered'];

export function OrdersPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [detail, setDetail] = useState(null); // 订单详情 + 物流
  const [refundOrder, setRefundOrder] = useState(null); // 退款弹窗
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.request('GET', '/orders', { page: 1, page_size: 50 });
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

  const openDetail = async (id) => {
    try {
      const d = await client.request('GET', `/orders/${id}`);
      setDetail(d);
    } catch (e) {
      message.error((e && e.message) || '加载详情失败');
    }
  };

  const refund = async (values) => {
    try {
      const r = await client.request('POST', '/tickets/refund', null, {
        order_id: refundOrder.id,
        reason: values.reason,
      });
      message.success(`已提交退款申请，工单 ${r.ticket_id}，待人工审批`);
      setRefundOrder(null);
      form.resetFields();
      await load();
    } catch (e) {
      message.error((e && e.message) || '退款申请失败');
    }
  };

  const columns = [
    { title: '订单号', dataIndex: 'order_no' },
    { title: '商品名称', dataIndex: 'product_names', render: (names) => (names || []).join('、') },
    { title: '状态', dataIndex: 'status', render: (s) => <Tag color={colorOf(ORDER_STATUS, s)}>{labelOf(ORDER_STATUS, s)}</Tag> },
    { title: '实付', dataIndex: 'pay_amount' },
    { title: '物流', dataIndex: 'logistics_status', render: (s) => <Tag color={colorOf(LOGISTICS_STATUS, s)}>{labelOf(LOGISTICS_STATUS, s)}</Tag> },
    {
      title: '操作',
      render: (_, r) => (
        <Space>
          <Button size="small" onClick={() => openDetail(r.id)}>详情</Button>
          {REFUNDABLE.includes(r.status) && (
            <Button size="small" type="primary" onClick={() => setRefundOrder(r)}>退款</Button>
          )}
        </Space>
      ),
    },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;
  if (items.length === 0) return <AppEmpty description="暂无订单" />;

  return (
    <>
      <AppTable columns={columns} dataSource={items} />

      <Drawer title="订单详情" open={!!detail} onClose={() => setDetail(null)} width={420}>
        {detail && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="订单号">{detail.order.order_no}</Descriptions.Item>
            <Descriptions.Item label="状态">
              <Tag color={colorOf(ORDER_STATUS, detail.order.status)}>{labelOf(ORDER_STATUS, detail.order.status)}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="实付金额">{detail.order.pay_amount}</Descriptions.Item>
            <Descriptions.Item label="物流公司">{detail.logistics.company || '—'}</Descriptions.Item>
            <Descriptions.Item label="运单号">{detail.logistics.tracking_no || '—'}</Descriptions.Item>
            <Descriptions.Item label="物流状态">
              <Tag color={colorOf(LOGISTICS_STATUS, detail.logistics.status)}>{labelOf(LOGISTICS_STATUS, detail.logistics.status)}</Tag>
            </Descriptions.Item>
          </Descriptions>
        )}
      </Drawer>

      <Modal
        title={`申请退款（订单 ${refundOrder ? refundOrder.order_no : ''}）`}
        open={!!refundOrder}
        onCancel={() => setRefundOrder(null)}
        onOk={() => form.submit()}
        okText="提交"
        cancelText="取消"
      >
        <Form form={form} layout="vertical" onFinish={refund}>
          <Form.Item name="reason" label="退款原因" rules={[{ required: true, message: '请输入原因' }]}>
            <Input.TextArea rows={3} placeholder="请说明退款原因" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
