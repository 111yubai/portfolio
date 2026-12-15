// 三态状态机 + rAF 文本节流。
// STREAM_TEXT（默认）/ TOOL_CALLING / DONE|ERROR。

export const StreamState = {
  STREAM_TEXT: 'STREAM_TEXT',
  TOOL_CALLING: 'TOOL_CALLING',
  DONE: 'DONE',
  ERROR: 'ERROR',
};


export class StreamProcessor {
  constructor({ onToken, onToolCall, onToolCallEnd, onCard, onDone, onError } = {}) {
    this.state = StreamState.STREAM_TEXT;
    this.cb = { onToken, onToolCall, onToolCallEnd, onCard, onDone, onError };
  }

  processEvent({ event, data }) {
    if (data === null) return; // 心跳/空帧跳过
    switch (event) {
      case 'message': {
        if (this.state === StreamState.TOOL_CALLING) {
          this.state = StreamState.STREAM_TEXT; // 下个 message 自动回到 STREAM_TEXT
          this.cb.onToolCallEnd && this.cb.onToolCallEnd();
        }
        this.cb.onToken && this.cb.onToken(data.delta && data.delta.content || '');
        break;
      }
      case 'tool_call': {
        this.state = StreamState.TOOL_CALLING;
        this.cb.onToolCall && this.cb.onToolCall(data.name, data.arguments || {}); // 空 arguments 也要占位
        break;
      }
      case 'card': {
        this.cb.onCard && this.cb.onCard(data.tool, data.result || {});
        break;
      }
      case 'done': {
        this.state = StreamState.DONE;
        this.cb.onDone && this.cb.onDone(data.finish_reason, data.usage, data);
        break;
      }
      case 'error': {
        this.state = StreamState.ERROR;
        this.cb.onError && this.cb.onError(data.error && data.error.code, data.error && data.error.message);
        break;
      }
    }
  }
}


// rAF 文本节流：合并多个 token，一帧只渲染一次。
export function createTokenBuffer(render, raf) {
  const schedule = raf || ((cb) => requestAnimationFrame(cb));
  let pending = '';
  let scheduled = false;
  return {
    append(token) {
      pending += token;
      if (!scheduled) {
        scheduled = true;
        schedule(() => {
          scheduled = false;
          const text = pending;
          pending = '';
          if (text) render(text);
        });
      }
    },
    flush() {
      const text = pending;
      pending = '';
      if (text) render(text);
    },
  };
}
