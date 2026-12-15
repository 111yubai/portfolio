// 购物车（customer）：商品/单价/数量/小计 + 合计，可改数量/删除。
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Card, InputNumber, message } from 'antd';
import { AppEmpty } from '../components/Empty.jsx';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { AppTable } from '../components/Table.jsx';
import { useAuth } from '../state/auth.jsx';

export function CartPage() {
  const { client } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.request('GET', '/cart');
      setItems(Array.isArray(data) ? data : []);
    } catch (e) {
      setError((e && e.message) || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
  }, [load]);

  const updateQty = async (item, qty) => {
    try {
      await client.request('PUT', `/cart/items/${item.id}`, null, { quantity: qty });
      await load();
    } catch (e) {
      message.error((e && e.message) || '更新失败');
    }
  };

  const remove = async (item) => {
    try {
      await client.request('DELETE', `/cart/items/${item.id}`);
      await load();
    } catch (e) {
      message.error((e && e.message) || '删除失败');
    }
  };

  const [checkingOut, setCheckingOut] = useState(false);

  const checkout = async () => {
    setCheckingOut(true);
    try {
      const r = await client.request('POST', '/cart/checkout', null, {});
      message.success(`下单成功，订单号 ${r.order_no}（待支付）`);
      await load();
    } catch (e) {
      message.error((e && e.message) || '结算失败');
    } finally {
      setCheckingOut(false);
    }
  };

  const total = useMemo(() => items.reduce((s, it) => s + (Number(it.subtotal) || 0), 0), [items]);

  const columns = [
    {
      title: '商品',
      dataIndex: 'name',
      render: (v, r) => (
        <div>
          <div className="cart-name">{v}</div>
          <div className="cart-sku">SKU {r.sku}</div>
        </div>
      ),
    },
    { title: '单价', dataIndex: 'price', render: (v) => `¥${v}` },
    {
      title: '数量',
      dataIndex: 'quantity',
      render: (v, r) => <InputNumber min={1} value={v} onChange={(n) => n && updateQty(r, n)} />,
    },
    { title: '小计', dataIndex: 'subtotal', render: (v) => `¥${v}` },
    {
      title: '操作',
      render: (_, r) => <Button size="small" danger onClick={() => remove(r)}>删除</Button>,
    },
  ];

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  return (
    <Card title="我的购物车">
      {items.length === 0 ? (
        <AppEmpty description="购物车是空的" />
      ) : (
        <>
          <AppTable columns={columns} dataSource={items} rowKey="id" pagination={false} />
          <div className="cart-total">
            合计：<span className="cart-total-amount">¥{total.toFixed(2)}</span>
            <Button type="primary" loading={checkingOut} onClick={checkout} style={{ marginLeft: 16 }}>
              结算
            </Button>
          </div>
        </>
      )}
    </Card>
  );
}
