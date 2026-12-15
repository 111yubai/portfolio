import React from 'react';
import { Button, Result } from 'antd';

export function AppError({ title = '出错了', message = '加载失败，请稍后重试', onRetry }) {
  return (
    <Result
      status="error"
      title={title}
      subTitle={message}
      extra={onRetry ? <Button onClick={onRetry}>重试</Button> : undefined}
    />
  );
}
