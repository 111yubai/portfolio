// 登录/注册页：切换登录与注册，JWT 认证（access 1h / refresh 7d）。
import React, { useState } from 'react';
import { Button, Card, Form, Input, message } from 'antd';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../state/auth.jsx';

export function LoginPage() {
  const { login, client } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState('login');
  const [loading, setLoading] = useState(false);

  const onLogin = async (values) => {
    setLoading(true);
    try {
      await login(values.username, values.password);
      navigate('/', { replace: true });
    } catch (e) {
      message.error((e && e.message) || '登录失败');
    } finally {
      setLoading(false);
    }
  };

  const onRegister = async (values) => {
    setLoading(true);
    try {
      await client.request('POST', '/auth/register', null, {
        username: values.username,
        password: values.password,
        email: values.email,
      });
      message.success('注册成功，请登录');
      setMode('login');
    } catch (e) {
      message.error((e && e.message) || '注册失败');
    } finally {
      setLoading(false);
    }
  };

  const switchText = mode === 'login' ? '没有账号？去注册' : '已有账号？去登录';

  return (
    <div className="login-page">
      <Card title={mode === 'login' ? '登录' : '注册'} style={{ width: 360 }}>
        {mode === 'login' ? (
          <Form layout="vertical" onFinish={onLogin}>
            <Form.Item name="username" label="用户名" rules={[{ required: true, message: '请输入用户名' }]}>
              <Input placeholder="用户名" data-testid="username" />
            </Form.Item>
            <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}>
              <Input.Password placeholder="密码" data-testid="password" />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={loading} block data-testid="login-btn">登录</Button>
            <Button type="link" block onClick={() => setMode('register')} data-testid="to-register">{switchText}</Button>
          </Form>
        ) : (
          <Form layout="vertical" onFinish={onRegister}>
            <Form.Item name="username" label="用户名" rules={[{ required: true, message: '请输入用户名' }]}>
              <Input placeholder="用户名" data-testid="reg-username" />
            </Form.Item>
            <Form.Item name="password" label="密码" rules={[{ required: true, min: 6, message: '至少 6 位' }]}>
              <Input.Password placeholder="密码（至少 6 位）" data-testid="reg-password" />
            </Form.Item>
            <Form.Item name="email" label="邮箱">
              <Input placeholder="邮箱（选填）" data-testid="reg-email" />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={loading} block data-testid="register-btn">注册</Button>
            <Button type="link" block onClick={() => setMode('login')} data-testid="to-login">{switchText}</Button>
          </Form>
        )}
      </Card>
    </div>
  );
}
