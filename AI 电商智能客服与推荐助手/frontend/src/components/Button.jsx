// 二次封装：业务页只调封装组件，不裸用 AntD 默认样式。
import React from 'react';
import { Button as AntButton } from 'antd';

export function AppButton({ children, ...props }) {
  return <AntButton {...props}>{children}</AntButton>;
}
