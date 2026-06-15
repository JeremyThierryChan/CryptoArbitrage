import React, { useEffect, useState } from 'react'
import { Card, Switch, Table, Button, Typography, message, Tag, Alert } from 'antd'
import { ReloadOutlined, ExperimentOutlined, WarningOutlined } from '@ant-design/icons'
import { getExchanges, toggleExchange, getBalance } from '../api'

const { Title } = Typography

const MODE_BANNER = {
  paper:   { type: 'warning', text: '模拟盘模式 — 真实行情，不下真实订单，所有交易所均使用虚拟余额' },
  testnet: { type: 'info',    text: '测试网模式 — 支持测试网的交易所已切到测试端点，下真实测试单' },
  live:    { type: 'error',   text: '🔴 实盘模式 — 所有交易所运行在主网，可能下达真实订单' },
}

export default function Exchanges({ snapshot }) {
  const [exchanges, setExchanges] = useState([])
  const [balances, setBalances] = useState({})
  const [loading, setLoading] = useState(false)
  const [toggling, setToggling] = useState({})

  const load = async () => {
    setLoading(true)
    try {
      const r = await getExchanges()
      setExchanges(r.data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  useEffect(() => {
    if (snapshot?.exchanges) setExchanges(snapshot.exchanges)
  }, [snapshot])

  const handleToggle = async (id, enabled) => {
    setToggling(t => ({ ...t, [id]: true }))
    try {
      await toggleExchange(id, enabled)
      message.success(`${id} 已${enabled ? '启用' : '禁用'}`)
      await load()
    } catch (e) {
      message.error(e.response?.data?.detail || '操作失败')
    } finally {
      setToggling(t => ({ ...t, [id]: false }))
    }
  }

  const fetchBalance = async (id) => {
    try {
      const r = await getBalance(id)
      setBalances(b => ({ ...b, [id]: r.data }))
    } catch {
      message.warning(`${id} 余额获取失败`)
    }
  }

  const tradingMode = snapshot?.runner?.trading_mode ?? 'paper'
  const banner = MODE_BANNER[tradingMode] ?? MODE_BANNER.paper

  const columns = [
    { title: '交易所', dataIndex: 'label', key: 'label', width: 120 },
    {
      title: '状态',
      key: 'status',
      width: 100,
      render: (_, r) => (
        r.connected
          ? <Tag color="green">已连接</Tag>
          : r.enabled
            ? <Tag color="orange">连接中</Tag>
            : <Tag>未启用</Tag>
      ),
    },
    {
      title: '模式',
      key: 'testnet',
      width: 120,
      render: (_, r) => {
        if (!r.testnet_supported) return <Tag>仅正式盘</Tag>
        return r.testnet
          ? <Tag color="gold" icon={<ExperimentOutlined />}>测试网/Demo</Tag>
          : <Tag color="red" icon={<WarningOutlined />}>正式盘</Tag>
      },
    },
    {
      title: '启用',
      key: 'enabled',
      width: 80,
      render: (_, r) => (
        <Switch
          checked={r.enabled}
          loading={toggling[r.id]}
          onChange={(v) => handleToggle(r.id, v)}
        />
      ),
    },
    {
      title: 'USDT 余额',
      key: 'balance',
      render: (_, r) => {
        const b = balances[r.id]
        if (!r.connected) return '-'
        if (!b) return (
          <Button size="small" onClick={() => fetchBalance(r.id)}>查询</Button>
        )
        return (
          <span>
            ${b.free?.toFixed(2)} 可用
            {b.testnet && <Tag color="gold" style={{ marginLeft: 6, fontSize: 11 }}>测试网</Tag>}
          </span>
        )
      },
    },
  ]

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', marginBottom: 16, gap: 12 }}>
        <Title level={4} style={{ margin: 0 }}>交易所管理</Title>
        <Button icon={<ReloadOutlined />} onClick={load} size="small">刷新</Button>
      </div>

      <Alert
        type={banner.type}
        showIcon
        icon={tradingMode === 'live' ? <WarningOutlined /> : <ExperimentOutlined />}
        message={banner.text}
        description="交易模式为全局设置，在左侧边栏「交易模式」处统一切换；下方各所「模式」列反映当前生效的端点。"
        style={{ marginBottom: 16 }}
      />

      <Card>
        <Table
          loading={loading}
          dataSource={exchanges}
          rowKey="id"
          columns={columns}
          pagination={false}
          size="middle"
          rowClassName={(r) => r.testnet && r.connected ? 'testnet-row' : ''}
        />
      </Card>

      <Card size="small" style={{ marginTop: 16, background: '#1a1a1a', border: '1px solid #303030' }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          📌 <b>测试网注册</b>：
          Binance → <a href="https://testnet.binancefuture.com" target="_blank" rel="noreferrer">testnet.binancefuture.com</a>
          &nbsp;｜&nbsp;
          Bybit → <a href="https://testnet.bybit.com" target="_blank" rel="noreferrer">testnet.bybit.com</a>
          &nbsp;｜&nbsp;
          OKX → App 内「模拟盘」开关（使用正式账号 Key，无需单独注册）
        </Typography.Text>
      </Card>
    </div>
  )
}
