// 商品管理（admin）：商品 CRUD + 分类 + CSV 导入/导出。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Tag, Upload, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { PRODUCT_STATUS } from '../config/labels.js';
import { BASE_URL } from '../api/client.mjs';
import { useAuth } from '../state/auth.jsx';

export function AdminPage() {
  const { client, token } = useAuth();
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState(null); // 正在编辑的商品（null=新增）
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, c] = await Promise.all([
        client.request('GET', '/products', { page: 1, page_size: 100 }),
        client.request('GET', '/categories'),
      ]);
      setProducts((p && p.items) || []);
      setCategories((c && c.items) || []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
  }, [load]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setCreateOpen(true);
  };

  const openEdit = (product) => {
    setEditing(product);
    form.setFieldsValue({
      sku: product.sku,
      name: product.name,
      price: product.price,
      category_id: product.category_id,
      stock_quantity: product.stock_quantity,
    });
    setCreateOpen(true);
  };

  const saveProduct = async (values) => {
    try {
      if (editing) {
        await client.request('PUT', `/products/${editing.id}`, null, {
          name: values.name,
          price: String(values.price),
          stock_quantity: values.stock_quantity || 0,
        });
        message.success('已更新');
      } else {
        await client.request('POST', '/products', null, {
          sku: values.sku,
          name: values.name,
          price: String(values.price),
          category_id: values.category_id,
          stock_quantity: values.stock_quantity || 0,
        });
        message.success('创建成功');
      }
      setCreateOpen(false);
      setEditing(null);
      form.resetFields();
      await load();
    } catch (e) {
      message.error((e && e.message) || (editing ? '更新失败' : '创建失败'));
    }
  };

  const deleteProduct = async (id) => {
    try {
      await client.request('DELETE', `/products/${id}`);
      message.success('已删除');
      await load();
    } catch (e) {
      message.error((e && e.message) || '删除失败');
    }
  };

  const download = async (path) => {
    try {
      const resp = await fetch(`${BASE_URL}${path}`, { headers: { Authorization: `Bearer ${token}` } });
      if (!resp.ok) throw new Error(`请求失败（${resp.status}）`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = path.includes('orders') ? 'orders.csv' : 'products.csv';
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      message.error((e && e.message) || '导出失败');
    }
  };

  const importProducts = async (file) => {
    const fd = new FormData();
    fd.append('file', file);
    try {
      const resp = await fetch(`${BASE_URL}/admin/import/products`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      });
      const env = await resp.json();
      if (!resp.ok) throw new Error(env.detail || '导入失败');
      const d = env.data || {};
      message.success(`导入完成：成功 ${d.success ?? 0}，失败 ${d.failed ?? 0}`);
      await load();
    } catch (e) {
      message.error((e && e.message) || '导入失败');
    }
    return false; // 阻止 Upload 默认上传
  };

  const catMap = {};
  categories.forEach((c) => { catMap[c.id] = c.name; });

  const columns = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: 'SKU', dataIndex: 'sku' },
    { title: '名称', dataIndex: 'name' },
    { title: '分类', dataIndex: 'category_id', render: (id) => catMap[id] || id },
    { title: '价格', dataIndex: 'price' },
    { title: '库存', dataIndex: 'stock_quantity' },
    { title: '状态', dataIndex: 'status', render: (s) => <Tag color={s === 'on_sale' ? 'green' : 'default'}>{PRODUCT_STATUS[s] || s}</Tag> },
    {
      title: '操作',
      render: (_, r) => (
        <Space>
          <Button size="small" onClick={() => openEdit(r)}>编辑</Button>
          <Popconfirm title="确认删除该商品？" onConfirm={() => deleteProduct(r.id)}>
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  return (
    <div>
      <Card
        title="商品管理"
        extra={
          <Space wrap>
            <Upload beforeUpload={importProducts} showUploadList={false} accept=".csv">
              <Button>导入商品 CSV</Button>
            </Upload>
            <Button onClick={() => download('/admin/export/products')}>导出商品</Button>
            <Button onClick={() => download('/admin/export/orders?fmt=csv')}>导出订单</Button>
            <Button type="primary" onClick={openCreate}>新增商品</Button>
          </Space>
        }
      >
        {products.length === 0 ? <AppEmpty description="暂无商品" /> : <AppTable columns={columns} dataSource={products} />}
      </Card>

      <Modal
        title={editing ? '编辑商品' : '新增商品'}
        open={createOpen}
        onCancel={() => { setCreateOpen(false); setEditing(null); }}
        onOk={() => form.submit()}
        okText={editing ? '保存' : '创建'}
        cancelText="取消"
      >
        <Form form={form} layout="vertical" onFinish={saveProduct}>
          {!editing && (
            <Form.Item name="sku" label="SKU" rules={[{ required: true, message: '请输入 SKU' }]}>
              <Input placeholder="如 P1004" />
            </Form.Item>
          )}
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="商品名称" />
          </Form.Item>
          <Form.Item name="price" label="价格" rules={[{ required: true, message: '请输入价格' }]}>
            <InputNumber min={0} style={{ width: '100%' }} placeholder="如 199.00" />
          </Form.Item>
          {!editing && (
            <Form.Item name="category_id" label="分类" rules={[{ required: true, message: '请选择分类' }]}>
              <Select placeholder="选择分类" options={categories.map((c) => ({ value: c.id, label: c.name }))} />
            </Form.Item>
          )}
          <Form.Item name="stock_quantity" label="库存" initialValue={0}>
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
