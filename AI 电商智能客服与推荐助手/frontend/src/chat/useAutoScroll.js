// 自动滚动：新消息滚到底；用户上滑翻历史时不强制拉回。
import { useCallback, useEffect, useState } from 'react';

export function useAutoScroll(ref, dep) {
  const [pinned, setPinned] = useState(true);
  useEffect(() => {
    const el = ref && ref.current;
    if (el && pinned) el.scrollTop = el.scrollHeight;
  }, [dep, pinned, ref]);
  const onScroll = useCallback(() => {
    const el = ref && ref.current;
    if (!el) return;
    setPinned(el.scrollHeight - el.scrollTop - el.clientHeight <= 50);
  }, [ref]);
  return { pinned, onScroll };
}
