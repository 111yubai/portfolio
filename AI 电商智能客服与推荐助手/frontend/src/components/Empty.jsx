import React from 'react';
import { Empty as AntEmpty } from 'antd';

export function AppEmpty({ description = '暂无数据' }) {
  return <AntEmpty description={description} />;
}
