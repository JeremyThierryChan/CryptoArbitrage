import React, { useEffect, useState } from 'react'
import { Card, Table, Tag, Typography, Button, Space, Popconfirm, message } from 'antd'
import { ReloadOutlined, DeleteOutlined, ArrowRightOutlined } from '@ant-design/icons'
import { getOrders, clearOrders } from '../api'
import dayjs from 'dayjs'

const { Title, Text } = Typography

function LegCell({ order }) {
  if (!order) return <Text type="secondary">—</Text>
  return (
    <div style={{ lineHeight: 1.4 }}>
      <Text strong style={{ fontSize: 12 }}>{order.exchange}</Text>
      <br />
      <Text style={{ fontSize: 12 }}>
        ${order.avg_fill_price?.toFixed(4)}
        <Text type="secondary" style={{ marginLeft: 6, fontSize: 11 }}>
          × {order.filled_amount?.toFixed(4) ?? order.amount?.toFixed(4)}
        </Text>
      </Text>
      <br />
      <Text type="secondary" style={{ fontSize: 11 }}>
        手续费 ${order.fee_usd?.toFixed(4)}
      </Text>
    </div>
  )
}

function groupIntoPairs(orders) {
  const byTrade = {}
  orders.forEach(o => {
    if (!byTrade[o.trade_id]) byTrade[o.trade_id] = []
    byTrade[o.trade_id].push(o)
  })

  const pairs = []
  Object.entries(byTrade).forEach(([tradeId, tradeOrders]) => {
    // 按 phase 分组：有 phase 字段用 phase，没有的旧记录按时间顺序前 2 = open
    const openOrders  = tradeOrders.filter(o => (o.phase ?? 'open') === 'open')
    const closeOrders = tradeOrders.filter(o => o.phase === 'close')

    const allFees = tradeOrders.reduce((s, o) => s + (o.fee_usd || 0), 0)

    const openLong   = openOrders.find(o => o.leg === 'long')  || openOrders[0]
    const openShort  = openOrders.find(o => o.leg === 'short') || openOrders[1]
    const closeLong  = closeOrders.find(o => o.leg === 'long')  || closeOrders[0]
    const closeShort = closeOrders.find(o => o.leg === 'short') || closeOrders[1]

    const openFee  = openOrders.reduce((s, o) => s + (o.fee_usd || 0), 0)
    const closeFee = closeOrders.reduce((s, o) => s + (o.fee_usd || 0), 0)

    const firstOrder = tradeOrders[0]

    // 开仓行
    if (openLong || openShort) {
      pairs.push({
        key:      `${tradeId}-open`,
        trade_id: Number(tradeId),
        event:    'open',
        symbol:   firstOrder.symbol,
        is_paper: firstOrder.is_paper,
        long:     openLong,
        short:    openShort,
        pair_fee: openFee,
        all_fees: allFees,
        gross_pnl: null,
        net_pnl:   null,
        time: openOrders.reduce(
          (l, o) => (new Date(o.created_at) > new Date(l) ? o.created_at : l),
          openOrders[0]?.created_at
        ),
        status: openOrders.every(o => o.status === 'filled') ? 'filled'
              : openOrders.some(o => o.status === 'failed')  ? 'failed' : 'partial',
      })
    }

    // 平仓行（只在有平仓订单时显示）
    if (closeLong || closeShort) {
      let gross_pnl = null
      let net_pnl   = null
      if (openLong && openShort && closeLong && closeShort) {
        const size = closeLong.filled_amount ?? closeLong.amount ?? 0
        const pnlL = ((closeLong.avg_fill_price  || 0) - (openLong.avg_fill_price  || 0)) * size
        const pnlS = ((openShort.avg_fill_price  || 0) - (closeShort.avg_fill_price || 0)) * size
        gross_pnl  = pnlL + pnlS
        net_pnl    = gross_pnl - allFees
      }
      pairs.push({
        key:      `${tradeId}-close`,
        trade_id: Number(tradeId),
        event:    'close',
        symbol:   firstOrder.symbol,
        is_paper: firstOrder.is_paper,
        long:     closeLong,
        short:    closeShort,
        pair_fee: closeFee,
        all_fees: allFees,
        gross_pnl,
        net_pnl,
        time: closeOrders.reduce(
          (l, o) => (new Date(o.created_at) > new Date(l) ? o.created_at : l),
          closeOrders[0]?.created_at
        ),
        status: closeOrders.every(o => o.status === 'filled') ? 'filled'
              : closeOrders.some(o => o.status === 'failed')  ? 'failed' : 'partial',
      })
    }
  })

  return pairs.sort((a, b) => {
    if (b.trade_id !== a.trade_id) return b.trade_id - a.trade_id
    return a.event === 'open' ? -1 : 1
  })
}

const EVENT_COLOR = { open: 'blue', close: 'default' }
const EVENT_LABEL = { open: '开仓', close: '平仓' }
const STATUS_COLOR = { filled: 'green', partial: 'orange', failed: 'red' }
const STATUS_LABEL = { filled: '完成', partial: '部分', failed: '失败' }

export default function Orders() {
  const [orders, setOrders]   = useState([])
  const [loading, setLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const r = await getOrders({ limit: 200 })
      setOrders(r.data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const pairs = groupIntoPairs(orders)

  const columns = [
    {
      title: '交易#',
      dataIndex: 'trade_id',
      key: 'trade_id',
      width: 70,
      render: (v, r) => (
        <Space direction="vertical" size={2}>
          <Text strong style={{ fontSize: 13 }}>#{v}</Text>
          {r.is_paper && <Tag color="gold" style={{ fontSize: 10, padding: '0 4px', margin: 0 }}>模拟</Tag>}
        </Space>
      ),
    },
    {
      title: '事件',
      dataIndex: 'event',
      key: 'event',
      width: 70,
      render: v => <Tag color={EVENT_COLOR[v]}>{EVENT_LABEL[v]}</Tag>,
    },
    {
      title: '交易对',
      dataIndex: 'symbol',
      key: 'symbol',
      width: 110,
      render: v => <Text style={{ fontSize: 12 }}>{v}</Text>,
    },
    {
      title: '多腿',
      key: 'long',
      render: (_, r) => <LegCell order={r.long} />,
    },
    {
      title: '',
      key: 'arrow',
      width: 24,
      render: () => <ArrowRightOutlined style={{ color: '#555', fontSize: 12 }} />,
    },
    {
      title: '空腿',
      key: 'short',
      render: (_, r) => <LegCell order={r.short} />,
    },
    {
      title: '手续费',
      key: 'fee',
      width: 100,
      render: (_, r) => r.event === 'close' ? (
        <div>
          <Text style={{ fontSize: 12 }}>${r.all_fees?.toFixed(4)}</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 10 }}>四笔合计</Text>
        </div>
      ) : (
        <div>
          <Text style={{ fontSize: 12 }}>${r.pair_fee?.toFixed(4)}</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 10 }}>开仓两笔</Text>
        </div>
      ),
    },
    {
      title: '毛利润',
      key: 'gross_pnl',
      width: 90,
      render: (_, r) => {
        if (r.gross_pnl == null) return <Text type="secondary" style={{ fontSize: 11 }}>—</Text>
        const color = r.gross_pnl >= 0 ? '#52c41a' : '#ff4d4f'
        return (
          <Text style={{ fontSize: 12, color }}>
            {r.gross_pnl >= 0 ? '+' : ''}{r.gross_pnl.toFixed(4)}
          </Text>
        )
      },
    },
    {
      title: '净利润',
      key: 'net_pnl',
      width: 110,
      render: (_, r) => {
        if (r.net_pnl == null) return <Text type="secondary" style={{ fontSize: 11 }}>—</Text>
        const color = r.net_pnl >= 0 ? '#52c41a' : '#ff4d4f'
        return (
          <Text strong style={{ fontSize: 13, color }}>
            {r.net_pnl >= 0 ? '+' : ''}{r.net_pnl.toFixed(4)}
          </Text>
        )
      },
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 70,
      render: v => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag>,
    },
    {
      title: '时间',
      dataIndex: 'time',
      key: 'time',
      width: 110,
      render: v => <Text style={{ fontSize: 11 }}>{dayjs(v).format('MM-DD HH:mm:ss')}</Text>,
    },
  ]

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', marginBottom: 16, gap: 12 }}>
        <Title level={4} style={{ margin: 0 }}>订单记录</Title>
        <Button icon={<ReloadOutlined />} onClick={load} size="small">刷新</Button>
        <Popconfirm
          title="确认清空所有订单？"
          description="将删除所有订单记录，此操作不可恢复。"
          onConfirm={async () => {
            try {
              const r = await clearOrders()
              message.success(`已清空 ${r.data.cleared} 条订单记录`)
              load()
            } catch {
              message.error('清空失败')
            }
          }}
          okText="确认清空"
          cancelText="取消"
          okButtonProps={{ danger: true }}
          disabled={orders.length === 0}
        >
          <Button danger size="small" icon={<DeleteOutlined />} disabled={orders.length === 0}>
            清空订单
          </Button>
        </Popconfirm>
      </div>
      <Card>
        <Table
          loading={loading}
          dataSource={pairs}
          rowKey="key"
          columns={columns}
          size="small"
          pagination={{ pageSize: 20 }}
          scroll={{ x: 780 }}
          rowClassName={r => r.is_paper ? 'paper-order-row' : ''}
        />
      </Card>
    </div>
  )
}
