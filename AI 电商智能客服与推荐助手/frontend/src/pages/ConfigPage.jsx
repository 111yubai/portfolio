// 模型/Prompt 配置版本管理（admin）：列表 + 写入（版本化）+ 一键回滚。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Form, Input, Modal, Popconfirm, Space, Tag, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { useAuth } from '../state/auth.jsx';

export function ConfigPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.request('GET', '/admin/config');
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

  const save = async (values) => {
    let value = values.value;
    try {
      value = JSON.parse(values.value); // 尝试按 JSON 解析
    } catch {
      /* 保持字符串 */
    }
    try {
      const r = await client.request('POST', '/admin/config', null, { key: values.key, value, note: values.note });
      if (r.status === 'rejected') {
        message.error(r.error || '配置被拒绝');
      } else {
        message.success(`已写入 ${r.key}@${r.version}`);
      }
      setOpen(false);
      form.resetFields();
      await load();
    } catch (e) {
      message.error((e && e.message) || '写入失败');
    }
  };

  const rollback = async (key) => {
    try {
      await client.request('POST', `/admin/config/${key}/rollback`, null, {});
      message.success(`${key} 已回滚`);
      await load();
    } catch (e) {
      message.error((e && e.message) || '回滚失败');
    }
  };

  const columns = [
    { title: '配置 key', dataIndex: 'key' },
    { title: '版本', dataIndex: 'version', render: (v) => <Tag>{v}</Tag> },
    { title: '值', dataIndex: 'value', render: (v) => <span>{typeof v === 'string' ? v : JSON.stringify(v)}</span> },
    { title: '备注', dataIndex: 'change_note' },
    {
      title: '操作',
      render: (_, r) => (
        <Popconfirm title="回滚到上一版本？" onConfirm={() => rollback(r.key)}>
          <Button size="small">回滚</Button>
        </Popconfirm>
      ),
    },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  return (
    <div>
      <Card
        title="模型 / Prompt 配置"
        extra={<Button type="primary" onClick={() => setOpen(true)}>新增配置</Button>}
      >
        {items.length === 0 ? <AppEmpty description="暂无配置" /> : <AppTable columns={columns} dataSource={items} rowKey="key" />}
      </Card>

      <Modal title="新增 / 更新配置" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} okText="保存" cancelText="取消">
        <Form form={form} layout="vertical" onFinish={save}>
          <Form.Item name="key" label="配置 key" rules={[{ required: true, message: '请输入 key' }]}>
            <Input placeholder="如 prompt_chat / threshold_cost" />
          </Form.Item>
          <Form.Item name="value" label="值（JSON 或纯文本）" rules={[{ required: true, message: '请输入值' }]}>
            <Input.TextArea rows={4} placeholder={'如 {"value": 50} 或一段 prompt 文本'} />
          </Form.Item>
          <Form.Item name="note" label="变更说明">
            <Input placeholder="本次改了什么" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
