// 知识库 + LLM 审计（admin）：知识条目 CRUD + LLM 调用审计列表。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Form, Input, Modal, Popconfirm, Select, Space, Tag, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { AUDIT_STATUS, KNOWLEDGE_TYPE } from '../config/labels.js';
import { useAuth } from '../state/auth.jsx';

const TYPE_OPTIONS = ['product', 'faq', 'policy', 'review_insight', 'prompt_template'].map((t) => ({ value: t, label: t }));

export function KnowledgePage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [audits, setAudits] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [k, a] = await Promise.all([
        client.request('GET', '/admin/knowledge'),
        client.request('GET', '/admin/llm-interactions'),
      ]);
      setItems((k && k.items) || []);
      setAudits((a && a.items) || []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
  }, [load]);

  const create = async (values) => {
    try {
      await client.request('POST', '/admin/knowledge', null, values);
      message.success('已创建');
      setCreateOpen(false);
      form.resetFields();
      await load();
    } catch (e) {
      message.error((e && e.message) || '创建失败');
    }
  };

  const remove = async (id) => {
    try {
      await client.request('DELETE', `/admin/knowledge/${id}`);
      message.success('已删除');
      await load();
    } catch (e) {
      message.error((e && e.message) || '删除失败');
    }
  };

  const rebuild = async () => {
    setRebuilding(true);
    try {
      await client.request('POST', '/admin/knowledge/rebuild', null, {});
      message.success('向量索引已重建');
      await load();
    } catch (e) {
      message.error((e && e.message) || '重建失败');
    } finally {
      setRebuilding(false);
    }
  };

  const knowledgeColumns = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: 'source_id', dataIndex: 'source_id' },
    { title: '类型', dataIndex: 'type', render: (t) => <Tag>{KNOWLEDGE_TYPE[t] || t}</Tag> },
    { title: '标题', dataIndex: 'title' },
    { title: '集合', dataIndex: 'collection' },
    { title: '向量数', dataIndex: 'embedding_count', width: 80 },
    {
      title: '状态',
      dataIndex: 'status',
      render: (s) => <Tag color={s === 'embedded' ? 'green' : 'orange'}>{s === 'embedded' ? '已嵌入' : '待嵌入'}</Tag>,
    },
    {
      title: '操作',
      render: (_, r) => (
        <Popconfirm title="确认删除？" onConfirm={() => remove(r.id)}>
          <Button size="small" danger>删除</Button>
        </Popconfirm>
      ),
    },
  ];

  const auditColumns = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: '模型', dataIndex: 'model' },
    { title: '提供方', dataIndex: 'provider' },
    { title: '状态', dataIndex: 'status', render: (s) => <Tag color={s === 'success' ? 'green' : 'red'}>{AUDIT_STATUS[s] || s}</Tag> },
    { title: 'tokens', dataIndex: 'total_tokens' },
    { title: '成本(USD)', dataIndex: 'cost_usd' },
    { title: '时间', dataIndex: 'created_at' },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  return (
    <div>
      <Card
        title="知识库"
        extra={
          <>
            <Button onClick={rebuild} loading={rebuilding} style={{ marginRight: 8 }}>重建索引</Button>
            <Button type="primary" onClick={() => setCreateOpen(true)}>新增知识</Button>
          </>
        }
      >
        {items.length === 0 ? <AppEmpty description="暂无知识" /> : <AppTable columns={knowledgeColumns} dataSource={items} />}
      </Card>

      <Card title="LLM 调用审计" style={{ marginTop: 16 }}>
        {audits.length === 0 ? <AppEmpty description="暂无审计" /> : <AppTable columns={auditColumns} dataSource={audits} />}
      </Card>

      <Modal title="新增知识" open={createOpen} onCancel={() => setCreateOpen(false)} onOk={() => form.submit()} okText="创建" cancelText="取消">
        <Form form={form} layout="vertical" onFinish={create}>
          <Form.Item name="source_id" label="source_id" rules={[{ required: true, message: '请输入 source_id' }]}>
            <Input placeholder="如 src_faq_2" />
          </Form.Item>
          <Form.Item name="type" label="类型" rules={[{ required: true, message: '请选择类型' }]}>
            <Select options={TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item name="title" label="标题" rules={[{ required: true, message: '请输入标题' }]}>
            <Input placeholder="标题" />
          </Form.Item>
          <Form.Item name="collection" label="集合" rules={[{ required: true, message: '请输入集合名' }]}>
            <Input placeholder="如 faq_knowledge" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
