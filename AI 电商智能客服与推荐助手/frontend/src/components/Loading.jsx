import React from 'react';
import { Spin } from 'antd';

export function AppLoading({ tip = '加载中...' }) {
  return <Spin tip={tip} />;
}
