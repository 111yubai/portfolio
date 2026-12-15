// 状态枚举 → 中文标签 + Tag 颜色（唯一来源，页面/卡片共用，禁止散写英文枚举）。
// 与后端 app/enums.py 的 OrderStatus / LogisticsStatus 对齐。

export const ORDER_STATUS = {
  pending: { label: '待支付', color: 'orange' },
  paid: { label: '已支付', color: 'blue' },
  shipped: { label: '已发货', color: 'geekblue' },
  delivered: { label: '已送达', color: 'green' },
  refunding: { label: '退款中', color: 'gold' },
  cancelled: { label: '已取消', color: 'default' },
  completed: { label: '已完成', color: 'green' },
};

export const LOGISTICS_STATUS = {
  not_shipped: { label: '未发货', color: 'default' },
  in_transit: { label: '运输中', color: 'blue' },
  out_for_delivery: { label: '派送中', color: 'cyan' },
  delivered: { label: '已签收', color: 'green' },
  returning: { label: '退货中', color: 'orange' },
  returned: { label: '已退回', color: 'default' },
  exception: { label: '物流异常', color: 'red' },
};

export function labelOf(map, value) {
  if (value == null || value === '') return '—';
  return (map[value] && map[value].label) || value;
}

export function colorOf(map, value) {
  return (map[value] && map[value].color) || 'default';
}
