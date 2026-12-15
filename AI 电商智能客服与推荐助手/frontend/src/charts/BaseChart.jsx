// 图表基础组件：init → setOption(notMerge) → resize → dispose 生命周期 + loading / 空态 / 错误态。
import React, { useEffect, useRef } from 'react';
import echarts from './echarts-setup.js';

export function BaseChart({ option, height = 280, loading = false, empty = false, error = null }) {
  if (empty) return <div className="chart-state" data-testid="chart-empty">暂无数据</div>;
  if (error) return <div className="chart-state" data-testid="chart-error">{error}</div>;
  return <ChartCanvas option={option} height={height} loading={loading} />;
}


function ChartCanvas({ option, height, loading }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const optionRef = useRef(option);
  const loadingRef = useRef(loading);
  optionRef.current = option;
  loadingRef.current = loading;

  // init + dispose（容器宽度为 0 时延迟 init，ResizeObserver 触发后补 init）
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    let chart = null;

    const initIfVisible = () => {
      if (el.clientWidth > 0 && !chart) {
        chart = echarts.init(el);
        chartRef.current = chart;
        if (optionRef.current) chart.setOption(optionRef.current, { notMerge: true });
        if (loadingRef.current) chart.showLoading({ text: '加载中' });
      }
    };

    initIfVisible();
    const observer = new ResizeObserver(() => {
      initIfVisible();
      if (chart) chart.resize();
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      if (chart) chart.dispose();
      chartRef.current = null;
    };
  }, []);

  // 数据更新：跳过初次（初始由 init 处理），后续 setOption notMerge 整份替换
  const firstOption = useRef(true);
  useEffect(() => {
    if (firstOption.current) { firstOption.current = false; return; }
    const chart = chartRef.current;
    if (chart && option) chart.setOption(option, { notMerge: true });
  }, [option]);

  // loading：跳过初次（初始由 init 处理）
  const firstLoading = useRef(true);
  useEffect(() => {
    if (firstLoading.current) { firstLoading.current = false; return; }
    const chart = chartRef.current;
    if (!chart) return;
    if (loading) chart.showLoading({ text: '加载中' });
    else chart.hideLoading();
  }, [loading]);

  return <div ref={containerRef} style={{ width: '100%', height }} data-testid="chart" />;
}
