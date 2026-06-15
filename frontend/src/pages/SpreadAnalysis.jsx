import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  Card, Select, Row, Col, Typography, Spin, Alert,
  InputNumber, Button, Tag, Tooltip, Divider, Space,
  Segmented, Radio, message, Statistic,
} from 'antd'
import {
  InfoCircleOutlined, ReloadOutlined, SaveOutlined,
  SwapOutlined, DeleteOutlined, CloudDownloadOutlined,
  StopOutlined, WifiOutlined, DisconnectOutlined,
} from '@ant-design/icons'
import { Progress } from 'antd'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid,
  Tooltip as RTooltip, ReferenceLine, ResponsiveContainer, Legend,
} from 'recharts'
import dayjs from 'dayjs'
import {
  getSpreadStats, setCustomThreshold, deleteCustomThreshold,
  getNasStatus, startBackfill, stopBackfill, getBackfillStatus,
} from '../api'

const { Title, Text } = Typography

const C = {
  historical: '#52c41a',
  realtime:   '#1677ff',
  mean:       '#faad14',
  openThr:    '#ff4d4f',
  closeThr:   '#fa8c16',
}

// ── 自定义 Tooltip ──────────────────────────────────────────────────────────

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: '#1a1a1a', border: '1px solid #333', borderRadius: 6,
      padding: '8px 12px', fontSize: 12,
    }}>
      <div style={{ color: '#888', marginBottom: 4 }}>{label}</div>
      {payload.map(p => p.value !== null && (
        <div key={p.dataKey} style={{ color: p.color }}>
          {p.dataKey === 'hist' ? '历史K线' : '实时快照'}：{p.value?.toFixed(4)}%
        </div>
      ))}
    </div>
  )
}

// ── 主组件 ─────────────────────────────────────────────────────────────────

export default function SpreadAnalysis({ snapshot }) {
  const [symbol,      setSymbol]      = useState(null)
  const [exA,         setExA]         = useState(null)
  const [exB,         setExB]         = useState(null)
  const [source,      setSource]      = useState('historical')  // 'historical' | 'realtime' | 'both'
  const [loading,     setLoading]     = useState(false)
  const [stats,       setStats]       = useState(null)
  const [error,       setError]       = useState(null)
  const [thrMode,     setThrMode]     = useState('auto')        // 'auto' | 'manual'
  const [manualOpen,  setManualOpen]  = useState(0.30)
  const [manualClose, setManualClose] = useState(0.10)
  const [saving,      setSaving]      = useState(false)
  const [deleting,    setDeleting]    = useState(false)
  const [nasInfo,     setNasInfo]     = useState(null)
  const [backfillSt,  setBackfillSt]  = useState(null)
  const [backfillBusy, setBackfillBusy] = useState(false)

  // 从 WebSocket snapshot 提取可用 symbol 列表和 exchange 列表
  const symbols   = [...new Set((snapshot?.opportunities ?? []).map(o => o.symbol))].sort()
  const exchanges = (snapshot?.exchanges ?? [])
    .filter(e => e.connected)
    .map(e => e.id)

  // 初始化默认值
  const initialized = useRef(false)
  useEffect(() => {
    if (initialized.current) return
    if (symbols.length && exchanges.length >= 2) {
      initialized.current = true
      setSymbol(s => s ?? symbols[0])
      setExA(a => a ?? exchanges[0])
      setExB(b => b ?? exchanges[1])
    }
  }, [symbols, exchanges])

  // NAS 状态查询
  const fetchNasInfo = useCallback(async () => {
    try {
      const r = await getNasStatus()
      setNasInfo(r.data)
    } catch { /* 静默失败 */ }
  }, [])

  // 挂载时检查后端回填状态，若已在运行则恢复轮询
  useEffect(() => {
    fetchNasInfo()
    getBackfillStatus()
      .then(r => {
        setBackfillSt(r.data)
        if (r.data.state === 'running') setBackfillBusy(true)
      })
      .catch(() => {})
  }, [fetchNasInfo])

  // 回填进度轮询（运行中时每 3 秒刷新）
  useEffect(() => {
    let timer = null
    const poll = async () => {
      try {
        const r = await getBackfillStatus()
        setBackfillSt(r.data)
        if (r.data.state === 'running') {
          timer = setTimeout(poll, 3000)
        } else {
          setBackfillBusy(false)
          if (r.data.state === 'done') fetchNasInfo()
        }
      } catch { setBackfillBusy(false) }
    }
    if (backfillBusy) {
      timer = setTimeout(poll, 1000)
    }
    return () => clearTimeout(timer)
  }, [backfillBusy, fetchNasInfo])

  const handleStartBackfill = async () => {
    setBackfillBusy(true)
    try {
      const r = await startBackfill(365)
      if (r.data.error) {
        message.error(r.data.error)
        setBackfillBusy(false)
      } else {
        message.success(`回填任务已启动：${r.data.total_tasks} 个下载任务`)
      }
    } catch (e) {
      message.error(e.response?.data?.detail ?? '启动失败')
      setBackfillBusy(false)
    }
  }

  const handleStopBackfill = async () => {
    try { await stopBackfill() } catch { /* ignore */ }
    setBackfillBusy(false)
  }

  // 加载统计数据
  const fetchStats = useCallback(async () => {
    if (!symbol || !exA || !exB || exA === exB) return
    setLoading(true)
    setError(null)
    try {
      const res = await getSpreadStats(symbol, exA, exB, 7)
      setStats(res.data)
      // 如果有自定义阈值，切换到手动模式并填充
      if (res.data?.custom_threshold) {
        setThrMode('manual')
        setManualOpen(res.data.custom_threshold.open_thr)
        setManualClose(res.data.custom_threshold.close_thr)
      }
    } catch {
      setError('加载失败，请检查交易所连接和数据积累情况')
    } finally {
      setLoading(false)
    }
  }, [symbol, exA, exB])

  useEffect(() => { fetchStats() }, [fetchStats])

  // ── 保存/删除自定义阈值 ─────────────────────────────────────────────────

  const handleSave = async () => {
    if (!symbol || !exA || !exB) return
    setSaving(true)
    try {
      await setCustomThreshold(symbol, exA, exB, manualOpen, manualClose)
      message.success(`已保存自定义阈值：开仓 ${manualOpen}%，平仓 ${manualClose}%`)
      fetchStats()
    } catch {
      message.error('保存失败')
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async () => {
    if (!symbol || !exA || !exB) return
    setDeleting(true)
    try {
      await deleteCustomThreshold(symbol, exA, exB)
      message.success('已清除自定义阈值，恢复统计阈值')
      setThrMode('auto')
      fetchStats()
    } catch {
      message.error('清除失败')
    } finally {
      setDeleting(false)
    }
  }

  // ── 数据选择 ────────────────────────────────────────────────────────────

  // 按字母序固定方向，显示时告知用户
  const [dispFirst, dispSecond] = exA && exB ? [exA, exB].sort() : [exA, exB]

  const rtStats   = stats?.realtime
  const histStats = stats?.historical

  // 当前激活的统计数据（用于统计卡片和自动阈值计算）
  const activeStats = source === 'realtime'   ? rtStats
                    : source === 'historical' ? histStats
                    : (rtStats?.sufficient ? rtStats : histStats)

  // 两条折线各自的历史数据
  const rtHistory   = (source !== 'historical') ? (rtStats?.history   ?? []) : []
  const histHistory = (source !== 'realtime')   ? (histStats?.history ?? []) : []

  // 合并为 Recharts 所需的 [{ts, label, rt, hist}] 格式
  const rtMap   = Object.fromEntries(rtHistory.map(h   => [h.ts, h.pct]))
  const histMap = Object.fromEntries(histHistory.map(h => [h.ts, h.pct]))
  const allTs   = [...new Set([...Object.keys(rtMap), ...Object.keys(histMap)])].sort()
  const chartData = allTs.map(ts => ({
    ts,
    label: dayjs(ts).format('MM-DD HH:mm'),
    rt:    rtMap[ts]  ?? null,
    hist:  histMap[ts] ?? null,
  }))

  const mean = activeStats?.mean ?? null
  const std  = activeStats?.std  ?? null

  // ── 阈值计算 ───────────────────────────────────────────────────────────

  // 成本基准（手续费 + 滑点），后端已对齐全局 min_spread_pct
  const minCostFloor = activeStats?.min_open_floor ?? null

  // 统计阈值（自动模式）— 直接用后端已内置成本底线的值，而非裸 μ±kσ
  const autoUpperOpen  = activeStats?.open_threshold        ?? null
  const autoLowerOpen  = activeStats?.open_threshold_lower  ?? null
  const autoUpperClose = activeStats?.close_threshold       ?? null
  const autoLowerClose = activeStats?.close_threshold_lower ?? null

  // 手动模式用对称阈值（绝对值）
  const upperOpen  = thrMode === 'auto' ? autoUpperOpen  : (manualOpen  ?? null)
  const lowerOpen  = thrMode === 'auto' ? autoLowerOpen  : -(manualOpen ?? 0)
  const upperClose = thrMode === 'auto' ? autoUpperClose : (manualClose ?? null)
  const lowerClose = thrMode === 'auto' ? autoLowerClose : -(manualClose ?? 0)

  const hasCustom = !!stats?.custom_threshold

  // ── 渲染 ───────────────────────────────────────────────────────────────

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>价差分析</Title>

      {/* 控制栏 */}
      <Card style={{ marginBottom: 16 }}>
        <Row gutter={[16, 12]} align="middle" wrap>
          <Col>
            <Space size={6}>
              <Text style={{ color: '#888' }}>品种</Text>
              <Select
                showSearch value={symbol} onChange={setSymbol}
                style={{ width: 200 }}
                placeholder="输入或选择交易对"
                options={symbols.length
                  ? symbols.map(s => ({ value: s, label: s }))
                  : [{ value: 'BTC/USDT:USDT', label: 'BTC/USDT:USDT' },
                     { value: 'ETH/USDT:USDT', label: 'ETH/USDT:USDT' }]}
                filterOption={(v, o) => o.value.toLowerCase().includes(v.toLowerCase())}
              />
            </Space>
          </Col>
          <Col>
            <Space size={6}>
              <Text style={{ color: '#888' }}>交易所</Text>
              <Select value={exA} onChange={setExA} style={{ width: 110 }}
                options={(exchanges.length ? exchanges : ['binance', 'okx', 'bybit'])
                  .map(e => ({ value: e, label: e }))} />
              <SwapOutlined style={{ color: '#444' }} />
              <Select value={exB} onChange={setExB} style={{ width: 110 }}
                options={(exchanges.length ? exchanges : ['binance', 'okx', 'bybit'])
                  .map(e => ({ value: e, label: e }))} />
            </Space>
          </Col>
          <Col>
            <Space size={6}>
              <Text style={{ color: '#888' }}>数据源</Text>
              <Segmented
                value={source} onChange={setSource}
                options={[
                  { label: '历史K线', value: 'historical' },
                  { label: '实时快照', value: 'realtime' },
                  { label: '两者叠加', value: 'both' },
                ]}
              />
            </Space>
          </Col>
          <Col>
            <Button icon={<ReloadOutlined />} onClick={fetchStats} loading={loading}>
              刷新
            </Button>
          </Col>
        </Row>

        {/* 价差方向说明 */}
        {dispFirst && dispSecond && dispFirst !== dispSecond && (
          <div style={{ marginTop: 10, color: '#555', fontSize: 12 }}>
            价差方向（固定）：
            <span style={{ color: '#666' }}>
              (价格<sub>{dispSecond}</sub> − 价格<sub>{dispFirst}</sub>) / 价格<sub>{dispFirst}</sub> × 100%
            </span>
            　正值 = <span style={{ color: '#52c41a' }}>{dispSecond}</span> 更贵，
            负值 = <span style={{ color: '#1677ff' }}>{dispFirst}</span> 更贵
          </div>
        )}
      </Card>

      {/* 历史数据存储状态 + 回填控制 */}
      <Card
        size="small"
        style={{ marginBottom: 16, borderColor: nasInfo?.nas_mounted ? '#2a4a2a' : nasInfo?.available ? '#3a3a1a' : '#3a2a1a' }}
        bodyStyle={{ padding: '10px 16px' }}
      >
        <Row align="middle" gutter={16} wrap>
          <Col>
            {nasInfo?.nas_mounted
              ? <Tag icon={<WifiOutlined />} color="success">NAS 已挂载</Tag>
              : nasInfo?.available
                ? <Tag icon={<DisconnectOutlined />} color="warning">本地缓存（NAS 未挂载）</Tag>
                : <Tag icon={<DisconnectOutlined />} color="error">存储不可用</Tag>
            }
          </Col>
          {nasInfo?.available && (
            <Col flex="1">
              <Space size={4} wrap>
                {!nasInfo?.nas_mounted && (
                  <Text style={{ color: '#faad14', fontSize: 12, marginRight: 4 }}>
                    数据存于本地 {nasInfo?.path}，挂载 NAS 请用 <code style={{ color: '#888' }}>./docker-start.sh</code> 启动
                  </Text>
                )}
                {Object.entries(nasInfo.exchanges ?? {}).map(([ex, info]) => (
                  <Tag key={ex} style={{ fontSize: 11, color: '#666' }}>
                    {ex} {info.symbol_count} 个品种
                  </Tag>
                ))}
                {Object.keys(nasInfo.exchanges ?? {}).length === 0 && (
                  <Text style={{ color: '#555', fontSize: 12 }}>暂无已下载数据，点击右侧按钮开始下载</Text>
                )}
              </Space>
            </Col>
          )}
          {!nasInfo?.available && (
            <Col flex="1">
              <Text style={{ color: '#666', fontSize: 12 }}>
                请通过 <code style={{ color: '#888' }}>./docker-start.sh</code> 启动（NAS 在线时自动挂载）
              </Text>
            </Col>
          )}
          <Col>
            {backfillSt?.state === 'running' ? (
              <Space>
                <Progress
                  percent={backfillSt.progress_pct ?? 0}
                  size="small"
                  style={{ width: 160 }}
                  format={p => `${p}%`}
                  status="active"
                />
                <Text style={{ color: '#666', fontSize: 11 }}>
                  {backfillSt.current}
                </Text>
                <Button size="small" danger icon={<StopOutlined />} onClick={handleStopBackfill}>
                  停止
                </Button>
              </Space>
            ) : (
              <Button
                size="small"
                icon={<CloudDownloadOutlined />}
                disabled={!nasInfo?.available || backfillBusy}
                loading={backfillBusy}
                onClick={handleStartBackfill}
              >
                下载历史 K 线
              </Button>
            )}
          </Col>
          <Col>
            <Button size="small" type="text" icon={<ReloadOutlined />}
              onClick={fetchNasInfo} style={{ color: '#555' }} />
          </Col>
        </Row>
        {backfillSt?.state === 'done' && (
          <div style={{ fontSize: 11, color: '#555', marginTop: 6 }}>
            上次回填完成：写入 {backfillSt.written?.toLocaleString()} 条 K 线，
            {backfillSt.errors} 个失败，完成于 {backfillSt.finished_at?.slice(0, 19)} UTC
          </div>
        )}
      </Card>

      {error && <Alert type="error" message={error} showIcon style={{ marginBottom: 16 }} />}

      {!loading && stats && !activeStats?.sufficient && (
        <Alert type="warning" showIcon style={{ marginBottom: 16 }}
          message={`数据积累中：${source === 'realtime' ? '实时快照' : '历史K线'}当前 ${activeStats?.n_samples ?? 0} 个对齐样本，需至少 120 个（约 2 小时）才启用动态阈值。可先下载历史数据。`}
        />
      )}

      <Spin spinning={loading}>
        {/* 图表 */}
        <Card style={{ marginBottom: 16 }} bodyStyle={{ padding: '12px 16px 8px' }}>
          {chartData.length === 0 ? (
            <div style={{
              height: 340, display: 'flex', alignItems: 'center',
              justifyContent: 'center', color: '#444', fontSize: 14,
            }}>
              暂无数据 — 请先在「回测」页面下载历史数据，或等待实时快照积累
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={340}>
              <LineChart data={chartData} margin={{ top: 10, right: 20, bottom: 0, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1a1a1a" />
                <XAxis dataKey="label"
                  tick={{ fill: '#444', fontSize: 10 }}
                  interval={Math.max(1, Math.floor(chartData.length / 12))}
                  minTickGap={40}
                />
                <YAxis
                  tick={{ fill: '#444', fontSize: 10 }}
                  tickFormatter={v => v.toFixed(3) + '%'}
                  width={72}
                />
                <RTooltip content={<ChartTooltip />} />
                <Legend
                  formatter={v => v === 'hist' ? '历史K线价差' : '实时快照价差'}
                  wrapperStyle={{ color: '#666', fontSize: 12 }}
                />

                {/* 零线 */}
                <ReferenceLine y={0} stroke="#2a2a2a" strokeDasharray="2 6" />

                {/* 成本基准线（手续费 + 滑点），灰色细虚线，不随统计变化 */}
                {minCostFloor !== null && (
                  <ReferenceLine y={minCostFloor} stroke="#3a3a3a" strokeDasharray="2 5" strokeWidth={1}
                    label={{ value: `成本基准 +${minCostFloor.toFixed(2)}%`, fill: '#555', fontSize: 9, position: 'insideTopLeft' }}
                  />
                )}
                {minCostFloor !== null && (
                  <ReferenceLine y={-minCostFloor} stroke="#3a3a3a" strokeDasharray="2 5" strokeWidth={1}
                    label={{ value: `成本基准 −${minCostFloor.toFixed(2)}%`, fill: '#555', fontSize: 9, position: 'insideBottomLeft' }}
                  />
                )}

                {/* 均值线 */}
                {mean !== null && (
                  <ReferenceLine y={mean} stroke={C.mean} strokeDasharray="5 4" strokeWidth={1.5}
                    label={{ value: `μ ${mean.toFixed(3)}%`, fill: C.mean, fontSize: 10, position: 'insideTopRight' }}
                  />
                )}

                {/* 开仓阈值（上/下）— 已含成本底线，不会低于基准 */}
                {upperOpen !== null && (
                  <ReferenceLine y={upperOpen} stroke={C.openThr} strokeDasharray="8 3" strokeWidth={1.5}
                    label={{ value: `开仓 +${upperOpen.toFixed(3)}%`, fill: C.openThr, fontSize: 10, position: 'insideTopRight' }}
                  />
                )}
                {lowerOpen !== null && (
                  <ReferenceLine y={lowerOpen} stroke={C.openThr} strokeDasharray="8 3" strokeWidth={1.5}
                    label={{ value: `开仓 ${lowerOpen.toFixed(3)}%`, fill: C.openThr, fontSize: 10, position: 'insideBottomRight' }}
                  />
                )}

                {/* 平仓阈值（上/下） */}
                {upperClose !== null && (
                  <ReferenceLine y={upperClose} stroke={C.closeThr} strokeDasharray="4 4" strokeWidth={1}
                    label={{ value: `平仓 +${upperClose.toFixed(3)}%`, fill: C.closeThr, fontSize: 10, position: 'insideTopRight' }}
                  />
                )}
                {lowerClose !== null && (
                  <ReferenceLine y={lowerClose} stroke={C.closeThr} strokeDasharray="4 4" strokeWidth={1}
                    label={{ value: `平仓 ${lowerClose.toFixed(3)}%`, fill: C.closeThr, fontSize: 10, position: 'insideBottomRight' }}
                  />
                )}

                {/* 数据折线 */}
                {source !== 'realtime' && (
                  <Line type="monotone" dataKey="hist"
                    stroke={C.historical} dot={false} strokeWidth={1.5}
                    connectNulls isAnimationActive={false}
                  />
                )}
                {source !== 'historical' && (
                  <Line type="monotone" dataKey="rt"
                    stroke={C.realtime} dot={false} strokeWidth={2}
                    connectNulls isAnimationActive={false}
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          )}
        </Card>

        {/* 统计 + 阈值设置 */}
        <Row gutter={16}>
          {/* 统计卡片 */}
          <Col xs={24} md={12}>
            <Card title="统计信息" style={{ height: '100%' }}>
              {activeStats ? (
                <>
                  <Row gutter={[16, 16]}>
                    <Col span={8}>
                      <Statistic title="均值 μ"
                        value={mean !== null ? mean.toFixed(4) : '—'} suffix="%" />
                    </Col>
                    <Col span={8}>
                      <Statistic title="标准差 σ"
                        value={std !== null ? std.toFixed(4) : '—'} suffix="%" />
                    </Col>
                    <Col span={8}>
                      <Statistic title="样本数" value={activeStats.n_samples ?? 0} />
                    </Col>
                  </Row>
                  <Divider style={{ margin: '12px 0' }} />
                  <Row gutter={[8, 8]} style={{ fontSize: 12, color: '#555' }}>
                    <Col span={12}>
                      数据窗口
                      <span style={{ float: 'right', color: '#888' }}>
                        {activeStats.window_days ?? 0} 天
                      </span>
                    </Col>
                    <Col span={12}>
                      数据源
                      <Tag style={{ float: 'right', fontSize: 11 }}
                        color={activeStats.source === 'realtime' ? 'blue' : 'green'}>
                        {activeStats.source === 'realtime' ? '实时快照' : '历史K线'}
                      </Tag>
                    </Col>
                    <Col span={24}>
                      p10 / p50 / p90
                      <span style={{ float: 'right', color: '#666' }}>
                        {activeStats.p10?.toFixed(3)} % &nbsp;/&nbsp;
                        {activeStats.p50?.toFixed(3)} % &nbsp;/&nbsp;
                        {activeStats.p90?.toFixed(3)} %
                      </span>
                    </Col>
                    {stats?.current_spread !== undefined && (
                      <Col span={24}>
                        当前价差
                        <span style={{ float: 'right', color: '#1677ff' }}>
                          {stats.current_spread?.toFixed(4)} %
                          {stats.z_score !== undefined && (
                            <span style={{ color: '#888', marginLeft: 8 }}>
                              z = {stats.z_score}
                            </span>
                          )}
                        </span>
                      </Col>
                    )}
                  </Row>
                </>
              ) : (
                <Text style={{ color: '#444' }}>暂无统计数据</Text>
              )}
            </Card>
          </Col>

          {/* 阈值设置卡片 */}
          <Col xs={24} md={12}>
            <Card
              title={
                <Space>
                  开平仓阈值设置
                  <Tooltip title="价差 ≥ 开仓阈值时触发开仓，≤ 平仓阈值时触发平仓。统计模式基于 μ±kσ 自动计算；手动模式可指定固定百分比，保存后对该品种所有方向生效（直到手动清除）。">
                    <InfoCircleOutlined style={{ color: '#555' }} />
                  </Tooltip>
                  {hasCustom && (
                    <Tag color="orange" style={{ fontSize: 11 }}>已有自定义阈值</Tag>
                  )}
                </Space>
              }
            >
              <Radio.Group
                value={thrMode}
                onChange={e => setThrMode(e.target.value)}
                style={{ marginBottom: 16, display: 'block' }}
              >
                <Radio value="auto" style={{ display: 'block', marginBottom: 8 }}>
                  <span style={{ color: '#aaa' }}>统计自动计算</span>
                  <span style={{ color: '#555', fontSize: 12, marginLeft: 8 }}>
                    μ ± 2σ，并不低于成本基准（手续费 + 滑点）
                  </span>
                </Radio>
                <Radio value="manual" style={{ display: 'block' }}>
                  <span style={{ color: '#aaa' }}>手动设置固定阈值</span>
                </Radio>
              </Radio.Group>

              {thrMode === 'auto' ? (
                <div style={{ fontSize: 12, lineHeight: 2 }}>
                  <Row gutter={8}>
                    <Col span={12}>
                      <span style={{ color: '#555' }}>开仓阈值（正方向）</span>
                      <span style={{ float: 'right', color: C.openThr }}>
                        {autoUpperOpen !== null ? `+${autoUpperOpen.toFixed(4)}%` : '—'}
                      </span>
                    </Col>
                    <Col span={12}>
                      <span style={{ color: '#555' }}>开仓阈值（负方向）</span>
                      <span style={{ float: 'right', color: C.openThr }}>
                        {autoLowerOpen !== null ? `${autoLowerOpen.toFixed(4)}%` : '—'}
                      </span>
                    </Col>
                    <Col span={12}>
                      <span style={{ color: '#555' }}>平仓阈值（正方向）</span>
                      <span style={{ float: 'right', color: C.closeThr }}>
                        {autoUpperClose !== null ? `+${autoUpperClose.toFixed(4)}%` : '—'}
                      </span>
                    </Col>
                    <Col span={12}>
                      <span style={{ color: '#555' }}>平仓阈值（负方向）</span>
                      <span style={{ float: 'right', color: C.closeThr }}>
                        {autoLowerClose !== null ? `${autoLowerClose.toFixed(4)}%` : '—'}
                      </span>
                    </Col>
                    <Col span={24}>
                      <span style={{ color: '#444' }}>成本基准（手续费+滑点）</span>
                      <span style={{ float: 'right', color: '#555' }}>
                        {minCostFloor !== null ? `±${minCostFloor.toFixed(3)}%` : '—'}
                      </span>
                    </Col>
                  </Row>
                  <div style={{ marginTop: 8, color: '#444' }}>
                    开仓线 = max(μ + 2σ, 成本基准)，不会低于手续费+滑点。数据不足时策略 fallback 到全局固定阈值。
                    {hasCustom && (
                      <span style={{ color: '#fa8c16' }}>
                        　当前已有手动覆盖阈值，策略不使用统计阈值。
                      </span>
                    )}
                  </div>
                </div>
              ) : (
                <>
                  <Row gutter={12} style={{ marginBottom: 12 }}>
                    <Col span={12}>
                      <Text style={{ color: '#888', display: 'block', marginBottom: 4, fontSize: 12 }}>
                        开仓阈值（对称 ±）
                        <Tooltip title="图表将在 +X% 和 -X% 处各画一条开仓线，分别对应价差偏高（做多靠前所）和偏低（做多靠后所）两个方向。">
                          <InfoCircleOutlined style={{ marginLeft: 4, color: '#444' }} />
                        </Tooltip>
                      </Text>
                      <InputNumber
                        value={manualOpen}
                        onChange={v => setManualOpen(v)}
                        min={0.01} max={10} step={0.01} precision={3}
                        addonAfter="%" style={{ width: '100%' }}
                      />
                    </Col>
                    <Col span={12}>
                      <Text style={{ color: '#888', display: 'block', marginBottom: 4, fontSize: 12 }}>
                        平仓阈值（对称 ±）
                      </Text>
                      <InputNumber
                        value={manualClose}
                        onChange={v => setManualClose(v)}
                        min={0} max={10} step={0.01} precision={3}
                        addonAfter="%" style={{ width: '100%' }}
                      />
                    </Col>
                  </Row>
                  <Space>
                    <Button
                      type="primary" size="small" icon={<SaveOutlined />}
                      loading={saving} onClick={handleSave}
                    >
                      保存并应用到策略
                    </Button>
                    {hasCustom && (
                      <Button
                        size="small" danger icon={<DeleteOutlined />}
                        loading={deleting} onClick={handleDelete}
                      >
                        清除自定义，恢复统计阈值
                      </Button>
                    )}
                  </Space>
                  <div style={{ color: '#444', fontSize: 11, marginTop: 8 }}>
                    保存后策略立即使用此阈值（重启后失效，下次重新设置）。
                  </div>
                </>
              )}
            </Card>
          </Col>
        </Row>
      </Spin>
    </div>
  )
}
