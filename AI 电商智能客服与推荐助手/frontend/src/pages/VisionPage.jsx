// 多模态识别（agent/admin）：上传图片/PDF → 异步 OCR/VLM 识别 → 轮询展示结果 + 低置信人工复核。
import React, { useState } from 'react';
import { Button, Card, Descriptions, Input, Space, Tag, Upload, message } from 'antd';
import { BASE_URL } from '../api/client.mjs';
import { VISION_ENGINE } from '../config/labels.js';
import { useAuth } from '../state/auth.jsx';

export function VisionPage() {
  const { token, client } = useAuth();
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState(null);
  const [taskId, setTaskId] = useState(null);
  const [error, setError] = useState(null);
  const [reviewText, setReviewText] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const poll = async (tid) => {
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      try {
        const d = await client.request('GET', `/tasks/${tid}`);
        if (d.status === 'success') {
          setResult(d.result || {});
          setReviewText((d.result && d.result.text) || '');
          return;
        }
        if (d.status === 'failed') {
          setError(d.error || '识别失败');
          return;
        }
      } catch (e) {
        setError((e && e.message) || '查询任务失败');
        return;
      }
    }
    setError('识别超时');
  };

  const upload = async (file) => {
    setUploading(true);
    setError(null);
    setResult(null);
    setTaskId(null);
    const fd = new FormData();
    fd.append('file', file);
    try {
      const resp = await fetch(`${BASE_URL}/vision/upload`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      });
      const envelope = await resp.json();
      if (!resp.ok) throw new Error(envelope.detail || '上传失败');
      message.success(`已提交识别任务 ${envelope.data.task_id}`);
      setTaskId(envelope.data.task_id);
      await poll(envelope.data.task_id);
    } catch (e) {
      setError((e && e.message) || '上传失败');
    } finally {
      setUploading(false);
    }
  };

  const submitReview = async () => {
    setSubmitting(true);
    try {
      await client.request('POST', `/vision/tasks/${taskId}/review`, null, {
        corrections: { text: reviewText },
      });
      message.success('已提交人工复核');
      setResult((prev) => ({ ...prev, needs_review: false, review_status: 'reviewed' }));
    } catch (e) {
      message.error((e && e.message) || '复核失败');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Card title="多模态识别（OCR → VLM 降级链）">
      <Upload beforeUpload={(f) => { upload(f); return false; }} showUploadList={false} accept="image/*,.pdf">
        <Button type="primary" loading={uploading}>上传图片 / PDF</Button>
      </Upload>

      {error && <div style={{ color: '#dc2626', marginTop: 16 }}>{error}</div>}

      {result && (
        <>
          <Descriptions column={1} bordered size="small" style={{ marginTop: 16 }}>
            <Descriptions.Item label="识别引擎">{VISION_ENGINE[result.engine] || result.engine}</Descriptions.Item>
            <Descriptions.Item label="置信度">{result.confidence}</Descriptions.Item>
            <Descriptions.Item label="识别文本">{result.text}</Descriptions.Item>
            {result.fields && Object.keys(result.fields).length > 0 && (
              <Descriptions.Item label="结构化字段">
                <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{JSON.stringify(result.fields, null, 2)}</pre>
              </Descriptions.Item>
            )}
            <Descriptions.Item label="状态">
              {result.needs_review ? <Tag color="orange">需人工复核</Tag> : <Tag color="green">通过</Tag>}
            </Descriptions.Item>
          </Descriptions>

          {result.needs_review && (
            <div style={{ marginTop: 16 }}>
              <h4>人工复核</h4>
              <Input.TextArea
                rows={3}
                value={reviewText}
                onChange={(e) => setReviewText(e.target.value)}
                placeholder="修正识别文本"
              />
              <Space style={{ marginTop: 8 }}>
                <Button type="primary" loading={submitting} onClick={submitReview}>提交复核</Button>
              </Space>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
