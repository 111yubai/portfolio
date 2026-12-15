// 运营数据（admin）：统计图表（分类分布/工单占比/LLM 指标）+ 评价分析。
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Card, Col, InputNumber, Row, Space, message } from 'antd';
import { AppError } from '../components/Error.jsx';
import { AppLoading } from '../components/Loading.jsx';
import { BaseChart, buildBarOption, buildLineOption, buildPieOption } from '../charts/index.js';
import { TICKET_TYPE } from '../config/labels.js';
import { BASE_URL } from '../api/client.mjs';
import { useAuth } from '../state/auth.jsx';

export function OpsPage() {
  const { client } = useAuth();
  const [products, setProducts] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [categories, setCategories] = useState([]);
  const [llmMetrics, setLlmMetrics] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [analyzeProductId, setAnalyzeProductId] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeTaskId, setAnalyzeTaskId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, t, c] = await Promise.all([
        client.request('GET', '/products', { page: 1, page_size: 100 }),
        client.request('GET', '/tickets', { page: 1, page_size: 100 }),
        client.request('GET', '/categories'),
      ]);
      setProducts((p && p.items) || []);
      setTickets((t && t.items) || []);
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

  const loadMetrics = useCallback(async () => {
    try {
      const resp = await fetch(`${BASE_URL}/metrics`);
      const text = await resp.text();
      const m = {};
      for (const line of text.split('\n')) {
        const mm = line.match(/^(\w+)\s+([\d.]+)$/);
        if (mm) m[mm[1]] = parseFloat(mm[2]);
      }
      setLlmMetrics(m);
    } catch {
      /* 忽略 */
    }
  }, []);

  useEffect(() => {
    loadMetrics();
  }, [loadMetrics]);

  const runAnalyze = async () => {
    if (!analyzeProductId) {
      message.warning('请输入商品 ID');
      return;
    }
    setAnalyzing(true);
    try {
      const r = await client.request('POST', '/reviews/analyze', null, { product_id: analyzeProductId });
      setAnalyzeTaskId(r.task_id);
      message.success(`已提交分析任务 ${r.task_id}`);
    } catch (e) {
      message.error((e && e.message) || '分析失败');
    } finally {
      setAnalyzing(false);
    }
  };

  if (loading) return <AppLoading />;
  if (error) return <AppError message={error} onRetry={load} />;

  const catMap = {};
  categories.forEach((c) => { catMap[c.id] = c.name; });
  const catCount = {};
  products.forEach((p) => { catCount[p.category_id] = (catCount[p.category_id] || 0) + 1; });
  const barData = Object.entries(catCount).map(([k, v]) => ({ name: catMap[k] || `分类 ${k}`, value: v }));

  const typeCount = {};
  tickets.forEach((t) => { typeCount[t.type] = (typeCount[t.type] || 0) + 1; });
  const pieData = Object.entries(typeCount).map(([k, v]) => ({ name: TICKET_TYPE[k] || k, value: v }));

  const lineData = [
    { name: '调用次数', value: llmMetrics.llm_calls_total || 0 },
    { name: 'Token 数', value: llmMetrics.llm_total_tokens || 0 },
    { name: '错误数', value: llmMetrics.llm_errors_total || 0 },
    { name: '平均延迟(ms)', value: llmMetrics.llm_avg_latency_ms || 0 },
  ];

  return (
    <div>
      <Row gutter={16}>
        <Col span={12}>
          <Card title="商品分类分布">
            <BaseChart option={buildBarOption(barData)} empty={barData.length === 0} />
          </Card>
        </Col>
        <Col span={12}>
          <Card title="工单类型占比">
            <BaseChart option={buildPieOption(pieData)} empty={pieData.length === 0} />
          </Card>
        </Col>
        <Col span={24} style={{ marginTop: 16 }}>
          <Card title="LLM 指标（成本/调用/延迟）">
            <BaseChart option={buildLineOption(lineData)} empty={lineData.every((d) => d.value === 0)} />
          </Card>
        </Col>
      </Row>

      <Card title="运维操作" style={{ marginTop: 16 }}>
        <Space wrap>
          <InputNumber min={1} placeholder="商品 ID" value={analyzeProductId} onChange={setAnalyzeProductId} />
          <Button type="primary" onClick={runAnalyze} loading={analyzing}>评价分析</Button>
          {analyzeTaskId && <span>任务：{analyzeTaskId}</span>}
        </Space>
      </Card>
    </div>
  );
}
