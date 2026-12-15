// 运营预警（admin）：列表 + 关闭/处理 + 手动触发扫描。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Segmented, Space, Tag, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { NOTIFY_STATUS } from '../config/labels.js';
import { useAuth } from '../state/auth.jsx';

const RULE_LABELS = {
  stock: '库存不足',
  negative_rate: '差评率过高',
  refund_rate: '退款率过高',
};

export function WarningsPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('open');
  const [scanning, setScanning] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const d = await client.request('GET', '/admin/warnings', filter === 'all' ? {} : { status: filter });
      setItems((d && d.items) || []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client, filter]);

  useEffect(() => {
    load();
  }, [load]);

  const close = async (warningId) => {
    try {
      await client.request('POST', `/admin/warnings/${warningId}/close`, null, {});
      message.success('已处理');
      await load();
    } catch (e) {
      message.error((e && e.message) || '处理失败');
    }
  };

  const triggerScan = async () => {
    setScanning(true);
    try {
      await client.request('POST', '/admin/jobs/alert_scan/run', null, {});
      message.success('预警扫描已触发');
      setFilter('all');
      await load();
    } catch (e) {
      message.error((e && e.message) || '扫描失败');
    } finally {
      setScanning(false);
    }
  };

  const columns = [
    { title: '商品 ID', dataIndex: 'product_id', width: 90 },
    {
      title: '规则',
      dataIndex: 'rule_key',
      render: (v) => <Tag color="red">{RULE_LABELS[v] || v}</Tag>,
    },
    { title: '依据', dataIndex: 'basis' },
    { title: '日期', dataIndex: 'warn_date', width: 110 },
    {
      title: '通知',
      dataIndex: 'notify_status',
      width: 80,
      render: (v) => <Tag color={v === 'sent' ? 'green' : 'default'}>{NOTIFY_STATUS[v] || v}</Tag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 80,
      render: (v) => <Tag color={v === 'open' ? 'red' : 'default'}>{v === 'open' ? '待处理' : '已关闭'}</Tag>,
    },
    {
      title: '操作',
      width: 90,
      render: (_, r) =>
        r.status === 'open' ? (
          <Button size="small" type="primary" onClick={() => close(r.warning_id)}>处理</Button>
        ) : null,
    },
  ];

  return (
    <Card
      title="运营预警"
      extra={
        <Space>
          <Segmented
            value={filter}
            onChange={setFilter}
            options={[
              { label: '待处理', value: 'open' },
              { label: '已关闭', value: 'closed' },
              { label: '全部', value: 'all' },
            ]}
          />
          <Button type="primary" loading={scanning} onClick={triggerScan}>立即扫描</Button>
        </Space>
      }
    >
      {loading ? <AppLoading /> : error ? <AppError message={error} onRetry={load} />
        : items.length === 0 ? <AppEmpty description="暂无预警" />
        : <AppTable columns={columns} dataSource={items} rowKey="warning_id" />}
    </Card>
  );
}
