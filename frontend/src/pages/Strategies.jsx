import React, { useEffect, useState } from 'react'
import {
  Card, Button, Switch, InputNumber, Typography, Row, Col,
  Tag, message, Space, Tooltip, Alert, Badge,
} from 'antd'
import { PlayCircleOutlined, PauseCircleOutlined, InfoCircleOutlined, WarningOutlined, CheckCircleOutlined, CloseCircleOutlined } from '@ant-design/icons'
import { Radio } from 'antd'
import { getRunnerStatus, startRunner, stopRunner, setPositionSize, toggleStrategy, getSpreadCloseMode, setSpreadCloseMode, getFeedHealth, setPaperMode, resetPaperMode, rebalancePaper, armLiveTrading, setRiskParams, getScanParams, setScanParams, getGradientParams, setGradientParams } from '../api'
import ModeSwitcher, { MODE_META } from '../components/ModeSwitcher'

const { Title, Text } = Typography

const STRATEGIES = [
  { key: 'spread', label: '跨交易所价差套利', desc: '同合约跨所价格差收敛' },
]

export default function Strategies({ snapshot }) {
  const [status, setStatus]               = useState(null)
  const [sizePct, setSizePct]             = useState(10)
  const [imbalancePct, setImbalancePct]   = useState(5)
  const [maxNotional, setMaxNotional]     = useState(0)       // 0 = 不限
  const [actionLoading, setActionLoading] = useState(false)
  const [closeMode,     setCloseMode]     = useState('conservative')
  const [feedHealth,    setFeedHealth]    = useState({})
  const [maxLossPct,    setMaxLossPct]    = useState(10)   // 显示为百分比
  const [maxHoldHours,  setMaxHoldHours]  = useState(24)
  const [tradingMode,   setTradingMode]   = useState('paper')
  const [liveArmed,     setLiveArmed]      = useState(false)
  const [paperBalance,  setPaperBalance]  = useState({})
  const [initBalance,   setInitBalance]   = useState(10000)
  const [paperLoading,  setPaperLoading]  = useState(false)
  const [minSpreadPct,  setMinSpreadPct]  = useState(0.5)   // 显示为百分比
  const [maxPositions,   setMaxPositions]  = useState(4)
  const [addZStep,       setAddZStep]      = useState(0.5)
  const [gradientRatios, setGradientRatios]= useState('1,2,4,8')

  const load = async () => {
    const r = await getRunnerStatus()
    setStatus(r.data)
    setSizePct(Math.round(r.data.position_size_pct * 100))
    setImbalancePct(Math.round(r.data.balance_imbalance_threshold * 100))
    setMaxNotional(r.data.max_notional_usd ?? 0)
    setMaxLossPct(Math.round((r.data.max_loss_pct ?? 0.10) * 100))
    setMaxHoldHours(r.data.max_hold_hours ?? 24)
    setTradingMode(r.data.trading_mode ?? 'paper')
    setLiveArmed(r.data.live_trading_armed ?? false)
    setInitBalance(r.data.paper_initial_balance_usd ?? 10000)
    if (r.data.paper_balances) setPaperBalance(r.data.paper_balances)
    const m = await getSpreadCloseMode()
    setCloseMode(m.data.mode)
    getScanParams().then(p => setMinSpreadPct(+(p.data.min_spread_pct * 100).toFixed(2))).catch(() => {})
    getFeedHealth().then(h => setFeedHealth(h.data)).catch(() => {})
    getGradientParams().then(g => {
      setMaxPositions(g.data.max_positions_per_pair)
      setAddZStep(g.data.add_position_z_step)
      setGradientRatios(g.data.gradient_size_ratios)
      setSizePct(+(g.data.position_size_pct * 100).toFixed(1))
    }).catch(() => {})
  }

  useEffect(() => {
    load()
    const timer = setInterval(() => {
      getFeedHealth().then(h => setFeedHealth(h.data)).catch(() => {})
    }, 15000)
    return () => clearInterval(timer)
  }, [])
  useEffect(() => {
    if (snapshot?.runner) {
      setStatus(snapshot.runner)
      if (snapshot.runner.trading_mode) setTradingMode(snapshot.runner.trading_mode)
      if (snapshot.runner.live_trading_armed != null) setLiveArmed(snapshot.runner.live_trading_armed)
      if (snapshot.runner.paper_balances) setPaperBalance(snapshot.runner.paper_balances)
    }
  }, [snapshot])

  const handleStartStop = async () => {
    setActionLoading(true)
    try {
      if (status?.running) {
        await stopRunner()
        message.success('已停止')
      } else {
        await startRunner()
        message.success('已启动')
      }
      await load()
    } catch {
      message.error('操作失败')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSavePositionSize = async () => {
    try {
      await setPositionSize(sizePct / 100, imbalancePct / 100, maxNotional)
      const capLabel = maxNotional > 0 ? `，上限 $${maxNotional}` : ''
      message.success(`已保存：每笔 ${sizePct}%，失衡告警 ${imbalancePct}%${capLabel}`)
    } catch {
      message.error('设置失败')
    }
  }

  const handleStrategyToggle = async (key, enabled) => {
    try {
      await toggleStrategy(key, enabled)
      await load()
    } catch {
      message.error('操作失败')
    }
  }

  const isRunning       = status?.running
  const enabledStrategies = status?.enabled_strategies || []

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>策略控制</Title>

      {/* 启动/停止 */}
      <Card style={{ marginBottom: 16 }}>
        <Row align="middle" gutter={24}>
          <Col>
            <Button
              type={isRunning ? 'default' : 'primary'}
              danger={isRunning}
              icon={isRunning ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
              loading={actionLoading}
              onClick={handleStartStop}
              size="large"
            >
              {isRunning ? '停止运行器' : '启动运行器'}
            </Button>
          </Col>
          <Col>
            <Tag
              color={
                status?.status === 'trading'    ? 'blue'   :
                status?.status === 'monitoring' ? 'orange' :
                status?.status === 'scanning'   ? 'green'  : 'default'
              }
              style={{ fontSize: 14, padding: '4px 12px' }}
            >
              {status?.status === 'trading'
                ? `交易中${(status.active_trade_count > 1) ? `（${status.active_trade_count}笔）` : ''}`
                : status?.status === 'monitoring'
                ? `监控中 ${status.active_trade_count} 笔（扫描已停止）`
                : status?.status === 'scanning'
                ? '扫描中'
                : '已停止'}
            </Tag>
          </Col>
        </Row>
      </Card>

      {/* 交易模式 */}
      <Card
        title={
          <Space>
            <span>交易模式</span>
            <Tag color={MODE_META[tradingMode]?.color} style={{ marginInlineEnd: 0 }}>
              {MODE_META[tradingMode]?.label}
            </Tag>
          </Space>
        }
        style={{
          marginBottom: 16,
          borderColor: MODE_META[tradingMode]?.color
            ? `${MODE_META[tradingMode].color}66`
            : undefined,
        }}
      >
        <Row align="middle" gutter={24} wrap>
          <Col>
            <ModeSwitcher mode={tradingMode} />
          </Col>
          <Col flex="auto">
            <Text type="secondary" style={{ fontSize: 12 }}>
              {MODE_META[tradingMode]?.desc}
            </Text>
          </Col>
        </Row>

        {/* 实盘下单总开关 */}
        {tradingMode === 'live' && (
          <Alert
            type={liveArmed ? 'error' : 'warning'}
            showIcon
            style={{ marginTop: 16 }}
            message={
              <Space>
                <Switch
                  checked={liveArmed}
                  loading={paperLoading}
                  onChange={async (checked) => {
                    setPaperLoading(true)
                    try {
                      await armLiveTrading(checked)
                      setLiveArmed(checked)
                      message.success(checked ? '🔴 实盘下单已开启' : '已关闭实盘下单')
                    } catch (e) {
                      message.error(e?.response?.data?.detail || '操作失败')
                    } finally {
                      setPaperLoading(false)
                    }
                  }}
                />
                <Text strong style={{ color: liveArmed ? '#ff4d4f' : '#faad14' }}>
                  {liveArmed
                    ? '允许实盘下单：已开启，策略将下达真实订单'
                    : '允许实盘下单：已关闭，策略只扫描不下真实单'}
                </Text>
              </Space>
            }
          />
        )}

        {/* 模拟盘：虚拟余额控制 */}
        {tradingMode === 'paper' && (
          <>
            <Row align="middle" gutter={24} wrap style={{ marginTop: 16 }}>
              <Col>
                <Space>
                  <Text type="secondary">每所初始余额</Text>
                  <InputNumber
                    value={initBalance}
                    onChange={setInitBalance}
                    min={100} step={1000} precision={0}
                    addonBefore="$"
                    style={{ width: 160 }}
                  />
                </Space>
              </Col>
              <Col>
                <Button
                  onClick={async () => {
                    setPaperLoading(true)
                    try {
                      const res = await setPaperMode(true, initBalance, true)
                      if (res.data.balances) setPaperBalance(res.data.balances)
                      message.success(`虚拟余额已重置为每所 $${initBalance}`)
                    } catch (e) {
                      message.error(e?.response?.data?.detail || '重置失败')
                    } finally {
                      setPaperLoading(false)
                    }
                  }}
                >
                  保存并重置
                </Button>
              </Col>
              <Col>
                <Tooltip title={`各所余额差异 ≥ ${imbalancePct}% 时，将可用余额均摊到平均值（保证金不动）`}>
                  <Button
                    onClick={async () => {
                      setPaperLoading(true)
                      try {
                        const res = await rebalancePaper()
                        if (res.data.rebalanced) {
                          if (res.data.after) setPaperBalance(res.data.after)
                          message.success('虚拟余额已均衡')
                        } else {
                          message.info(res.data.reason || '无需均衡')
                        }
                      } catch (e) {
                        message.error(e?.response?.data?.detail || '均衡失败')
                      } finally {
                        setPaperLoading(false)
                      }
                    }}
                    loading={paperLoading}
                  >
                    均衡资金
                  </Button>
                </Tooltip>
              </Col>
            </Row>

            {Object.keys(paperBalance).length > 0 && (
              <Row gutter={[16, 8]} style={{ marginTop: 16 }}>
                {Object.entries(paperBalance).map(([ex, b]) => (
                  <Col key={ex} xs={12} sm={8} md={6}>
                    <div style={{
                      padding: '8px 12px', borderRadius: 6,
                      background: '#221a00', border: '1px solid #3a2e00',
                    }}>
                      <Text style={{ color: '#888', fontSize: 11 }}>{ex}</Text>
                      <div>
                        <Text strong style={{ color: '#faad14' }}>
                          ${b.available?.toFixed(2)}
                        </Text>
                        {b.reserved > 0 && (
                          <Text type="secondary" style={{ fontSize: 11, marginLeft: 6 }}>
                            +${b.reserved?.toFixed(2)} 锁定
                          </Text>
                        )}
                      </div>
                    </div>
                  </Col>
                ))}
              </Row>
            )}
          </>
        )}
      </Card>

      {/* 开仓比例设置 */}
      <Card
        title="开仓比例设置"
        style={{ marginBottom: 16 }}
        extra={
          <Text style={{ color: '#555', fontSize: 12 }}>
            梯度四槽合计占余额最低交易所可用余额的比例
          </Text>
        }
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={
            <span>
              开仓逻辑：<b>min(A余额, B余额) × 梯度总仓位 × 当槽权重比 ÷ 当前价格 = 合约数量</b>
              <br />
              四槽按 <b>{gradientRatios}</b> 权重分配，合计 = 梯度总仓位。两腿等量，多空完全对冲。
            </span>
          }
        />

        <Row gutter={32} align="bottom">
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>梯度总仓位（四槽合计）</Text>
              <Tooltip title="四槽开仓额度之和占基准余额的百分比。各槽按权重比例分配此总额，例如 30% 按 1:2:4:8 分配。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={sizePct}
              onChange={setSizePct}
              min={0.1} max={100} step={1} precision={1}
              addonAfter="%"
              style={{ width: 130 }}
            />
          </Col>
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>余额失衡告警阈值</Text>
              <Tooltip title="两所余额差异超过此值时，开仓前发出警告提示补充资金。差异 < 阈值则视为相等，不提示。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={imbalancePct}
              onChange={setImbalancePct}
              min={1} max={50} step={1} precision={0}
              addonAfter="%"
              style={{ width: 130 }}
            />
          </Col>
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>单槽最大名义价值上限</Text>
              <Tooltip title="每槽绝对金额上限（USD）。0 = 仅按比例计算，无上限。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={maxNotional}
              onChange={setMaxNotional}
              min={0} step={100} precision={0}
              addonBefore="$"
              placeholder="0 = 不限"
              style={{ width: 160 }}
            />
          </Col>
          <Col>
            <Button type="primary" onClick={handleSavePositionSize}>
              保存
            </Button>
          </Col>
        </Row>

        {/* 各槽预览 */}
        {(() => {
          const parts = gradientRatios.split(',').map(s => parseFloat(s.trim())).filter(n => n > 0)
          const total = parts.reduce((a, b) => a + b, 0)
          const baseline = 10000
          return (
            <div style={{
              marginTop: 16, padding: '10px 14px', borderRadius: 8,
              background: '#0d0d0d', border: '1px solid #1e1e1e', fontSize: 12,
            }}>
              <div style={{ color: '#666', marginBottom: 8 }}>
                示例（基准余额 $10,000，总仓位 {sizePct}%）：
              </div>
              <Row gutter={12}>
                {parts.map((w, i) => {
                  const slotPct = (w / total) * sizePct
                  const slotUsd = baseline * slotPct / 100
                  return (
                    <Col key={i}>
                      <div style={{
                        padding: '6px 10px', borderRadius: 6,
                        background: '#111', border: '1px solid #222', textAlign: 'center',
                      }}>
                        <div style={{ color: '#888', fontSize: 11 }}>槽 {i + 1}</div>
                        <div style={{ color: '#aaa', fontWeight: 600 }}>{slotPct.toFixed(1)}%</div>
                        <div style={{ color: '#555' }}>${slotUsd.toFixed(0)}</div>
                      </div>
                    </Col>
                  )
                })}
                <Col style={{ display: 'flex', alignItems: 'center' }}>
                  <div style={{ color: '#555' }}>合计 {sizePct}% = ${(baseline * sizePct / 100).toFixed(0)}</div>
                </Col>
              </Row>
            </div>
          )
        })()}
      </Card>

      {/* 梯度开仓参数 */}
      <Card title="梯度开仓参数" style={{ marginBottom: 16 }}>
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={
            <span>
              首槽在价差 ≥ 开仓阈值时进场；第 n 槽额外要求价差再扩大 <b>n × 加仓步长 × σ</b>。
              仓位权重按比例字段分配，加起来等于梯度总仓位。
            </span>
          }
        />
        <Row gutter={32} align="bottom">
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>最大槽位数</Text>
              <Tooltip title="同一交易所对最多同时持有的仓位数量（1 = 不加仓，4 = 最多 4 笔）">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={maxPositions}
              onChange={setMaxPositions}
              min={1} max={10} step={1} precision={0}
              addonAfter="槽"
              style={{ width: 120 }}
            />
          </Col>
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>加仓步长（σ 倍数）</Text>
              <Tooltip title="每加一槽需要额外价差 = 步长 × σ（标准差）。步长越大，加仓条件越严格。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={addZStep}
              onChange={setAddZStep}
              min={0.1} max={2.0} step={0.1} precision={1}
              addonAfter="σ"
              style={{ width: 120 }}
            />
          </Col>
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>各槽权重比例</Text>
              <Tooltip title="逗号分隔的整数，代表各槽仓位权重。例如 1,2,4,8 表示四槽按 1:2:4:8 分配总仓位。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <input
              value={gradientRatios}
              onChange={e => setGradientRatios(e.target.value)}
              placeholder="1,2,4,8"
              style={{
                width: 130, height: 32, padding: '4px 8px',
                background: '#141414', border: '1px solid #434343',
                borderRadius: 6, color: '#fff', fontSize: 14,
              }}
            />
          </Col>
          <Col>
            <Button
              type="primary"
              onClick={async () => {
                try {
                  await setGradientParams({
                    max_positions_per_pair: maxPositions,
                    add_position_z_step:    addZStep,
                    position_size_pct:      sizePct / 100,
                    gradient_size_ratios:   gradientRatios,
                  })
                  message.success(`已保存：${maxPositions} 槽，步长 ${addZStep}σ，权重 ${gradientRatios}`)
                } catch (e) {
                  message.error(e?.response?.data?.detail || '保存失败')
                }
              }}
            >
              保存
            </Button>
          </Col>
        </Row>
      </Card>

      {/* 风控参数 */}
      <Card title="风控参数" style={{ marginBottom: 16 }}>
        <Row gutter={32} align="bottom">
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>单笔止损上限</Text>
              <Tooltip title="仓位亏损超过此比例时自动平仓。建议 5% ~ 15%。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={maxLossPct}
              onChange={setMaxLossPct}
              min={0.1} max={50} step={1} precision={1}
              addonAfter="%"
              style={{ width: 130 }}
            />
          </Col>
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>最大持仓时间</Text>
              <Tooltip title="超过此时间的仓位将被强制平仓，防止价差长期不收敛。建议 12h ~ 48h。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={maxHoldHours}
              onChange={setMaxHoldHours}
              min={0.5} max={168} step={1} precision={1}
              addonAfter="小时"
              style={{ width: 150 }}
            />
          </Col>
          <Col>
            <Button
              type="primary"
              onClick={async () => {
                try {
                  await setRiskParams(maxLossPct / 100, maxHoldHours)
                  message.success(`已保存：止损 ${maxLossPct}%，最长持仓 ${maxHoldHours}h`)
                } catch {
                  message.error('保存失败')
                }
              }}
            >
              保存
            </Button>
          </Col>
        </Row>
      </Card>

      {/* 扫描阈值 */}
      <Card title="价差扫描阈值" style={{ marginBottom: 16 }}
        extra={
          <Text type="secondary" style={{ fontSize: 12 }}>
            模拟盘往返成本 ≈ 0.32%（手续费 0.20% + 滑点 0.12%）
          </Text>
        }
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={
            <span>
              开仓阈值须 &gt; 往返成本才能盈利。保守模式下捕获价差约 70% × 阈值，
              建议 <b>阈值 ≥ 0.5%</b>（保守）或 <b>≥ 0.4%</b>（激进），否则手续费将吞噬利润。
            </span>
          }
        />
        <Row gutter={32} align="bottom">
          <Col>
            <div style={{ marginBottom: 6 }}>
              <Text style={{ color: '#aaa' }}>最小价差阈值</Text>
              <Tooltip title="跨所价差必须超过此值才开仓。单位：%。需同时覆盖往返手续费和滑点。">
                <InfoCircleOutlined style={{ color: '#555', marginLeft: 6 }} />
              </Tooltip>
            </div>
            <InputNumber
              value={minSpreadPct}
              onChange={setMinSpreadPct}
              min={0.05} max={10} step={0.1} precision={2}
              addonAfter="%"
              style={{ width: 150 }}
            />
          </Col>
          <Col>
            <Button
              type="primary"
              onClick={async () => {
                try {
                  await setScanParams(minSpreadPct / 100)
                  message.success(`已保存：最小价差阈值 ${minSpreadPct}%`)
                } catch {
                  message.error('保存失败')
                }
              }}
            >
              保存
            </Button>
          </Col>
          <Col flex="auto">
            <div style={{
              padding: '8px 12px', borderRadius: 6,
              background: '#0d0d0d', border: '1px solid #1e1e1e',
              color: '#666', fontSize: 12,
            }}>
              当前设置：开仓 ≥ <b style={{ color: '#aaa' }}>{minSpreadPct}%</b>，
              预期捕获（保守）≈ <b style={{ color: '#aaa' }}>{(minSpreadPct * 0.7).toFixed(3)}%</b>，
              净利润约 <b style={{ color: minSpreadPct * 0.7 > 0.32 ? '#52c41a' : '#ff4d4f' }}>
                {((minSpreadPct * 0.7 - 0.32) >= 0 ? '+' : '')}{(minSpreadPct * 0.7 - 0.32).toFixed(3)}%
              </b>
            </div>
          </Col>
        </Row>
      </Card>

      {/* 价差套利平仓模式 */}
      <Card title="价差套利平仓模式" style={{ marginBottom: 16 }}>
        <Radio.Group
          value={closeMode}
          onChange={async e => {
            const mode = e.target.value
            setCloseMode(mode)
            try {
              await setSpreadCloseMode(mode)
              message.success(mode === 'conservative' ? '已切换为保守模式' : '已切换为激进模式')
            } catch {
              message.error('切换失败')
            }
          }}
        >
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Radio value="conservative">
              <Space direction="vertical" size={2}>
                <Text strong>保守模式（默认）</Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  价差回归开仓侧平仓线即平。例：+0.124% 开仓 → +0.051% 平仓，利润约 0.073%。
                  持仓时间短，资金周转快，适合震荡频繁的品种。
                </Text>
              </Space>
            </Radio>
            <Radio value="aggressive">
              <Space direction="vertical" size={2}>
                <Text strong style={{ color: '#faad14' }}>激进模式</Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  等价差穿越均值到达对侧平仓线才平。例：+0.124% 开仓 → -0.051% 平仓，利润约 0.175%（约 2.4×）。
                  每笔收益更高，但持仓时间更长，价差若未能穿越零轴则一直持仓等待。
                </Text>
              </Space>
            </Radio>
          </Space>
        </Radio.Group>
      </Card>

      {/* 行情馈送健康状态 */}
      {Object.keys(feedHealth).length > 0 && (
        <Card title="行情馈送状态" style={{ marginBottom: 16 }}>
          <Row gutter={[12, 8]}>
            {Object.entries(feedHealth).map(([ex, h]) => (
              <Col key={ex}>
                <Space size={6}>
                  {h.healthy
                    ? <CheckCircleOutlined style={{ color: '#52c41a' }} />
                    : <CloseCircleOutlined style={{ color: '#ff4d4f' }} />}
                  <Text style={{ fontWeight: 500 }}>{ex}</Text>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {h.fresh}/{h.total} 新鲜
                    {h.last_update_secs !== null
                      ? `，${h.last_update_secs}s 前`
                      : '，未更新'}
                  </Text>
                </Space>
              </Col>
            ))}
          </Row>
        </Card>
      )}

      {/* 策略开关 */}
      <Row gutter={[16, 16]}>
        {STRATEGIES.map(s => (
          <Col xs={24} md={8} key={s.key}>
            <Card
              title={s.label}
              extra={
                <Switch
                  checked={enabledStrategies.includes(s.key)}
                  onChange={(v) => handleStrategyToggle(s.key, v)}
                />
              }
            >
              <Typography.Text type="secondary">{s.desc}</Typography.Text>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  )
}
