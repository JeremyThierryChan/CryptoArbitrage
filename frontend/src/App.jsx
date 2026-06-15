import React from 'react'
import { Routes, Route, NavLink, useLocation } from 'react-router-dom'
import { Layout, Menu, Badge, Typography } from 'antd'
import {
  DashboardOutlined, SwapOutlined, FundOutlined,
  OrderedListOutlined, ExperimentOutlined, ApiOutlined,
  FileTextOutlined, SettingOutlined, ThunderboltOutlined,
  LineChartOutlined,
} from '@ant-design/icons'
import { useWebSocket } from './useWebSocket'
import Dashboard from './pages/Dashboard'
import Exchanges from './pages/Exchanges'
import Strategies from './pages/Strategies'
import Positions from './pages/Positions'
import Orders from './pages/Orders'
import Backtest from './pages/Backtest'
import Docs from './pages/Docs'
import Settings from './pages/Settings'
import Opportunities from './pages/Opportunities'
import SpreadAnalysis from './pages/SpreadAnalysis'
import ModeSwitcher, { MODE_META } from './components/ModeSwitcher'

const { Content } = Layout

const SIDER_WIDTH = 188

// 所有可导航路径，供 selectedKey 计算使用
const ALL_KEYS = [
  '/opportunities', '/spread-analysis', '/positions', '/orders', '/backtest',
  '/exchanges', '/strategies', '/docs', '/settings',
]

const MENU_ITEMS = [
  { type: 'group', label: '跨交易所套利', children: [
    { key: '/opportunities',   icon: <ThunderboltOutlined />, label: <NavLink to="/opportunities">机会扫描</NavLink> },
    { key: '/spread-analysis', icon: <LineChartOutlined />,   label: <NavLink to="/spread-analysis">价差分析</NavLink> },
    { key: '/positions',       icon: <FundOutlined />,        label: <NavLink to="/positions">仓位</NavLink> },
    { key: '/orders',          icon: <OrderedListOutlined />, label: <NavLink to="/orders">订单</NavLink> },
    { key: '/backtest',        icon: <ExperimentOutlined />,  label: <NavLink to="/backtest">回测</NavLink> },
  ]},
  { type: 'group', label: '系统', children: [
    { key: '/',          icon: <DashboardOutlined />, label: <NavLink to="/">总览</NavLink> },
    { key: '/exchanges', icon: <ApiOutlined />,       label: <NavLink to="/exchanges">交易所</NavLink> },
    { key: '/strategies',icon: <SwapOutlined />,      label: <NavLink to="/strategies">策略</NavLink> },
    { key: '/docs',      icon: <FileTextOutlined />,  label: <NavLink to="/docs">文档</NavLink> },
    { key: '/settings',  icon: <SettingOutlined />,   label: <NavLink to="/settings">API Keys</NavLink> },
  ]},
]

export default function App() {
  const { snapshot, connected } = useWebSocket()
  const location = useLocation()

  const selectedKey =
    ALL_KEYS.find(k => location.pathname.startsWith(k)) ??
    (location.pathname === '/' ? '/' : undefined)

  const mode = snapshot?.runner?.trading_mode ?? 'paper'
  const armed = snapshot?.runner?.live_trading_armed ?? false
  const meta = MODE_META[mode] ?? MODE_META.paper

  return (
    <Layout style={{ minHeight: '100vh' }}>
      {/* 固定侧边栏：不随内容滚动 */}
      <div style={{
        position: 'fixed',
        left: 0, top: 0,
        width: SIDER_WIDTH,
        height: '100vh',
        background: '#141414',
        borderRight: '1px solid #1e1e1e',
        display: 'flex',
        flexDirection: 'column',
        zIndex: 100,
        overflow: 'hidden',
      }}>
        {/* Logo / 连接状态 / 全局交易模式 */}
        <div style={{ padding: '18px 14px 12px', borderBottom: '1px solid #1e1e1e', flexShrink: 0 }}>
          <Typography.Text strong style={{ fontSize: 15, color: '#fff' }}>
            ₿ CryptoArb
          </Typography.Text>
          <div style={{ marginTop: 5 }}>
            <Badge
              status={connected ? 'success' : 'error'}
              text={<span style={{ color: '#666', fontSize: 11 }}>{connected ? '已连接' : '断线'}</span>}
            />
          </div>

          {/* 全局交易模式选择器 */}
          <div style={{ marginTop: 12 }}>
            <div style={{
              fontSize: 10, color: '#666', marginBottom: 4,
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            }}>
              <span>交易模式</span>
              <span style={{ color: meta.color, fontWeight: 600 }}>
                {meta.label}{mode === 'live' && (armed ? ' · 已武装' : ' · 未武装')}
              </span>
            </div>
            <ModeSwitcher mode={mode} compact />
            {mode === 'live' && (
              <div style={{
                marginTop: 6, fontSize: 10, lineHeight: 1.4,
                color: armed ? '#ff4d4f' : '#faad14',
                border: `1px solid ${armed ? '#ff4d4f55' : '#faad1455'}`,
                borderRadius: 4, padding: '3px 6px',
              }}>
                {armed ? '🔴 真实下单已开启' : '🔴 实盘·下单总开关未开（策略页开启）'}
              </div>
            )}
          </div>
        </div>

        {/* 菜单（分组可滚动） */}
        <div style={{ flex: 1, overflowY: 'auto' }}>
          <Menu
            mode="inline"
            selectedKeys={[selectedKey]}
            style={{ background: '#141414', border: 'none', marginTop: 4 }}
            items={MENU_ITEMS}
          />
        </div>
      </div>

      {/* 主内容区：左边距 = 侧边栏宽度，独立滚动 */}
      <Layout style={{ marginLeft: SIDER_WIDTH }}>
        <Content style={{
          padding: 24,
          background: '#0d0d0d',
          minHeight: '100vh',
        }}>
          <Routes>
            <Route path="/"              element={<Dashboard snapshot={snapshot} />} />
            <Route path="/opportunities" element={<Opportunities snapshot={snapshot} />} />
            <Route path="/positions"     element={<Positions snapshot={snapshot} />} />
            <Route path="/orders"        element={<Orders />} />
            <Route path="/backtest"      element={<Backtest />} />
            <Route path="/spread-analysis" element={<SpreadAnalysis snapshot={snapshot} />} />
            <Route path="/exchanges"     element={<Exchanges snapshot={snapshot} />} />
            <Route path="/strategies"    element={<Strategies snapshot={snapshot} />} />
            <Route path="/docs"          element={<Docs />} />
            <Route path="/settings"      element={<Settings />} />
          </Routes>
        </Content>
      </Layout>
    </Layout>
  )
}
