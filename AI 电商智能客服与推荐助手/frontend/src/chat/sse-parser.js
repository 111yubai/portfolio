// SSE 帧解析：TextDecoder(stream:true) 解码 + buffer 缓存 + split('\n\n') 切帧 + pop() 留尾。
// 处理粘包与多字节字符截断；心跳/空帧（无 data 行）跳过。

export function createSSEDecoder() {
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  return {
    push(chunk) {
      buffer += decoder.decode(chunk, { stream: true });
      const frames = buffer.split('\n\n');
      buffer = frames.pop(); // 留尾（不完整的帧）
      return frames;
    },
    flush() {
      buffer += decoder.decode(); // 结束，flush 解码器内部残留的多字节
      const frames = buffer.split('\n\n').filter((f) => f.trim() !== '');
      buffer = '';
      return frames;
    },
  };
}


export function parseSSEFrame(frame) {
  let event = 'message'; // event 缺省当 message
  const dataLines = [];
  for (const line of frame.split('\n')) {
    if (line.startsWith(':')) continue;      // 注释（心跳）跳过
    if (line.startsWith('event:')) {
      event = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (dataLines.length === 0) return { event, data: null }; // 空帧/心跳 → data null
  const dataStr = dataLines.join('\n'); // data 多行用换行连接
  let data;
  try {
    data = JSON.parse(dataStr);
  } catch {
    data = null; // 非法 JSON → 跳过
  }
  return { event, data };
}


// 从 ReadableStream 读流并逐帧回调（fetch + ReadableStream，非 EventSource）。
export async function readStream(body, onEvent) {
  const reader = body.getReader();
  const decoder = createSSEDecoder();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const frame of decoder.push(value)) {
        const parsed = parseSSEFrame(frame);
        if (parsed.data !== null) onEvent(parsed);
      }
    }
    for (const frame of decoder.flush()) {
      const parsed = parseSSEFrame(frame);
      if (parsed.data !== null) onEvent(parsed);
    }
  } finally {
    reader.releaseLock();
  }
}
