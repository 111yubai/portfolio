// 对话流式渲染 hook：fetch + ReadableStream + AbortController + 状态机 + rAF 节流。
import { useCallback, useRef, useState } from 'react';
import { readStream } from './sse-parser.js';
import { StreamProcessor, StreamState, createTokenBuffer } from './stream-processor.js';

export function useChatStream({ fetchStream, onFinish }) {
  const [streaming, setStreaming] = useState(false);
  const [assistantText, setAssistantText] = useState('');
  const [toolCall, setToolCall] = useState(null);
  const [state, setState] = useState(StreamState.STREAM_TEXT);
  const [usage, setUsage] = useState(null);
  const [error, setError] = useState(null);
  const [awaitingApproval, setAwaitingApproval] = useState(null); // {gate_id, tool}
  const abortRef = useRef(null);
  const onFinishRef = useRef(onFinish);
  onFinishRef.current = onFinish;

  const start = useCallback(async (text) => {
    const controller = new AbortController();
    abortRef.current = controller;
    setStreaming(true);
    setAssistantText('');
    setToolCall(null);
    setError(null);
    setUsage(null);
    setState(StreamState.STREAM_TEXT);
    setAwaitingApproval(null);

    const acc = { text: '' }; // 累积最终全文（供 onFinish 提交）
    const cards = []; // 工具结果卡片（推荐/订单/工单）
    const buffer = createTokenBuffer((t) => {
      acc.text += t;
      setAssistantText((prev) => prev + t);
    });
    const finish = { state: StreamState.STREAM_TEXT, error: null };
    const processor = new StreamProcessor({
      onToken: (token) => buffer.append(token),
      onToolCall: (name) => setToolCall(name),
      onToolCallEnd: () => { buffer.flush(); setToolCall(null); },
      onCard: (tool, result) => cards.push({ tool, result }),
      onDone: (_reason, u, d) => {
        buffer.flush(); setUsage(u); setState(StreamState.DONE); finish.state = StreamState.DONE;
        if (d && d.finish_reason === 'awaiting_approval') {
          setAwaitingApproval({ gate_id: d.gate_id, tool: d.tool });
        }
      },
      onError: (_code, msg) => {
        buffer.flush(); setError(msg || '出错了'); setState(StreamState.ERROR);
        finish.state = StreamState.ERROR; finish.error = msg || '出错了';
      },
    });

    try {
      const response = await fetchStream({ signal: controller.signal });
      await readStream(response.body, (ev) => processor.processEvent(ev));
      if (processor.state !== StreamState.DONE && processor.state !== StreamState.ERROR) {
        buffer.flush();
        setState(StreamState.DONE); // 流正常结束但无 done 帧 → 兜底 DONE
        finish.state = StreamState.DONE;
      }
      if (onFinishRef.current) onFinishRef.current({ text: acc.text, state: finish.state, error: finish.error, cards });
    } catch (e) {
      const aborted = e && (e.name === 'AbortError' || e.code === 'ERR_CANCELED');
      if (!aborted) {
        buffer.flush();
        setError('连接中断，请重试');
        setState(StreamState.ERROR);
        if (onFinishRef.current) {
          onFinishRef.current({ text: acc.text, state: StreamState.ERROR, error: '连接中断，请重试', cards });
        }
      }
    } finally {
      buffer.flush();
      setStreaming(false);
      abortRef.current = null;
    }
  }, [fetchStream]);

  const stop = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
  }, []);

  const clearAwaitingApproval = useCallback(() => setAwaitingApproval(null), []);

  return { streaming, assistantText, toolCall, state, usage, error, awaitingApproval, start, stop, clearAwaitingApproval };
}
