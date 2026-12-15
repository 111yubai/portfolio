// 商品列表（customer）：商城卡片流 + 加入购物车 + 查看/写评价。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Col, Drawer, Form, Input, List, Rate, Row, Select, Space, Tag, message } from 'antd';
import { ShoppingCartOutlined, CommentOutlined } from '@ant-design/icons';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { PRODUCT_STATUS } from '../config/labels.js';
import { useAuth } from '../state/auth.jsx';

const COVER_GRADIENTS = [
  'linear-gradient(135deg, #002147, #0d7377)',
  'linear-gradient(135deg, #0d7377, #2c6e49)',
  'linear-gradient(135deg, #2c6e49, #7a9e7e)',
];

export function ProductsPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reviews, setReviews] = useState([]);
  const [reviewProduct, setReviewProduct] = useState(null); // 评价抽屉目标商品
  const [query, setQuery] = useState('');
  const [categories, setCategories] = useState([]);
  const [categoryId, setCategoryId] = useState(null);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, cats] = await Promise.all([
        client.request('GET', '/products', { page: 1, page_size: 50 }),
        client.request('GET', '/categories'),
      ]);
      setItems((data && data.items) || []);
      setCategories((cats && cats.items) || []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
  }, [load]);

  const addToCart = async (product) => {
    try {
      await client.request('POST', '/cart/items', null, { product_id: product.id, quantity: 1 });
      message.success('已加入购物车');
    } catch (e) {
      message.error((e && e.message) || '加入购物车失败');
    }
  };

  const openReviews = async (product) => {
    setReviewProduct(product);
    try {
      const data = await client.request('GET', `/products/${product.id}/reviews`, { page: 1, page_size: 50 });
      setReviews((data && data.items) || []);
    } catch {
      setReviews([]);
    }
  };

  const submitReview = async (values) => {
    try {
      await client.request('POST', '/reviews', null, {
        product_id: reviewProduct.id,
        rating: values.rating,
        content: values.content,
      });
      message.success('评价已提交');
      form.resetFields();
      await openReviews(reviewProduct);
    } catch (e) {
      message.error((e && e.message) || '评价失败');
    }
  };

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;
  if (items.length === 0) return <AppEmpty description="暂无商品" />;

  const catMap = {};
  categories.forEach((c) => { catMap[c.id] = c.name; });
  const q = query.trim().toLowerCase();
  const visible = items.filter((p) => {
    if (q && !((p.name || '').toLowerCase().includes(q) || (p.sku || '').toLowerCase().includes(q))) return false;
    if (categoryId && p.category_id !== categoryId) return false;
    return true;
  });

  return (
    <div>
      <div className="product-toolbar">
        <Space wrap>
          <Input.Search
            placeholder="搜索商品名称或 SKU"
            allowClear
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ maxWidth: 320 }}
          />
          <Select
            placeholder="全部分类"
            allowClear
            value={categoryId}
            onChange={setCategoryId}
            style={{ width: 160 }}
            options={categories.map((c) => ({ value: c.id, label: c.name }))}
          />
        </Space>
      </div>

      {visible.length === 0 ? (
        <AppEmpty description="无匹配商品" />
      ) : (
        <Row gutter={[16, 16]}>
        {visible.map((p, i) => (
          <Col xs={24} sm={12} lg={8} xl={6} key={p.id}>
            <Card
              hoverable
              className="product-card"
              cover={
                <div className="product-cover" style={{ background: COVER_GRADIENTS[i % COVER_GRADIENTS.length] }}>
                  <span className="product-cover-letter">{(p.name || '?').slice(0, 1)}</span>
                  <Tag className="product-cover-status" color={p.status === 'on_sale' ? 'green' : 'default'}>
                    {PRODUCT_STATUS[p.status] || p.status}
                  </Tag>
                </div>
              }
            >
              <div className="product-name">{p.name}</div>
              <div className="product-sku">SKU {p.sku} · {catMap[p.category_id] || '未分类'}</div>
              <div className="product-meta">
                <span className="product-price">¥{p.price}</span>
                <span className="product-stock">库存 {p.stock_quantity}</span>
              </div>
              <div className="product-actions">
                <Button type="primary" size="small" icon={<ShoppingCartOutlined />} onClick={() => addToCart(p)}>
                  加入购物车
                </Button>
                <Button size="small" icon={<CommentOutlined />} onClick={() => openReviews(p)}>
                  评价
                </Button>
              </div>
            </Card>
          </Col>
        ))}
        </Row>
      )}

      <Drawer
        title={reviewProduct ? `评价：${reviewProduct.name}` : '评价'}
        open={!!reviewProduct}
        onClose={() => setReviewProduct(null)}
        width={460}
      >
        <List
          size="small"
          dataSource={reviews}
          locale={{ emptyText: '暂无评价' }}
          renderItem={(r) => (
            <List.Item>
              <Space direction="vertical" size={0}>
                <Rate disabled value={r.rating} style={{ fontSize: 14 }} />
                <span>{r.content}</span>
              </Space>
            </List.Item>
          )}
        />
        <div style={{ marginTop: 16 }}>
          <h4>写评价</h4>
          <Form form={form} layout="vertical" onFinish={submitReview}>
            <Form.Item name="rating" label="评分" initialValue={5} rules={[{ required: true }]}>
              <Rate />
            </Form.Item>
            <Form.Item name="content" label="内容">
              <Input.TextArea rows={3} placeholder="评价内容" />
            </Form.Item>
            <Button type="primary" htmlType="submit">提交评价</Button>
          </Form>
        </div>
      </Drawer>
    </div>
  );
}
