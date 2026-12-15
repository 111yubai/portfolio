// 商品推荐（customer）：query → POST /recommend（SSE）→ 推荐卡片（含理由）+ 剔除列表。
import React, { useState } from 'react';
import { Button, Card, Col, Input, Row, Tag, message } from 'antd';
import { ShoppingCartOutlined } from '@ant-design/icons';
import { BASE_URL } from '../api/client.mjs';
import { readStream } from '../chat/sse-parser.js';
import { useAuth } from '../state/auth.jsx';

export function RecommendPage() {
  const { token, client } = useAuth();
  const [query, setQuery] = useState('');
  const [items, setItems] = useState([]);
  const [excluded, setExcluded] = useState([]);
  const [method, setMethod] = useState('');
  const [loading, setLoading] = useState(false);

  const recommend = async () => {
    if (!query.trim()) return;
    setLoading(true);
    setItems([]);
    setExcluded([]);
    const controller = new AbortController();
    try {
      const resp = await fetch(`${BASE_URL}/recommend`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ query: query.trim(), top_k: 5 }),
        signal: controller.signal,
      });
      if (!resp.ok) throw new Error(`请求失败（${resp.status}）`);
      await readStream(resp.body, ({ event, data }) => {
        if (event === 'recommend' && data) {
          setItems(data.items || []);
          setExcluded(data.excluded || []);
          setMethod(data.method || '');
        }
      });
      if (items.length === 0) message.info('暂无匹配商品');
    } catch (e) {
      message.error((e && e.message) || '推荐失败');
    } finally {
      setLoading(false);
    }
  };

  const addToCart = async (p) => {
    try {
      await client.request('POST', '/cart/items', null, { product_id: p.id, quantity: 1 });
      message.success('已加入购物车');
    } catch (e) {
      message.error((e && e.message) || '加入购物车失败');
    }
  };

  return (
    <div>
      <Card>
        <div style={{ display: 'flex', gap: 8 }}>
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onPressEnter={recommend}
            placeholder="想找什么？如：蓝牙耳机"
            data-testid="recommend-input"
          />
          <Button type="primary" onClick={recommend} loading={loading} data-testid="recommend-btn">推荐</Button>
        </div>
      </Card>
      <Row gutter={16} style={{ marginTop: 16 }}>
        {items.map((p) => (
          <Col span={8} key={p.id} style={{ marginBottom: 16 }}>
            <Card
              title={p.name}
              size="small"
              actions={[
                <Button key="cart" type="link" size="small" icon={<ShoppingCartOutlined />} onClick={() => addToCart(p)}>
                  加购
                </Button>,
              ]}
            >
              <div>SKU: {p.sku}</div>
              <div className="recommend-price">¥{p.price}</div>
              {p.reason && <div className="recommend-reason">{p.reason}</div>}
              <Tag color="blue">推荐{method === 'llm' ? ` · 分 ${p.score}` : ''}</Tag>
            </Card>
          </Col>
        ))}
      </Row>
      {excluded.length > 0 && (
        <Card title="已剔除（含原因）" size="small" style={{ marginTop: 8 }}>
          {excluded.map((e) => (
            <div key={e.product_id}>
              <Tag>{e.exclude_reason}</Tag> {e.name}
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
