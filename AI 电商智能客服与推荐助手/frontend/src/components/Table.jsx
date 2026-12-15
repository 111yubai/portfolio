import React from 'react';
import { Table as AntTable } from 'antd';

export function AppTable(props) {
  return <AntTable rowKey="id" size="middle" {...props} />;
}
