import React, { useState } from 'react'
import { Segmented, Modal, message } from 'antd'
import { ExclamationCircleFilled } from '@ant-design/icons'
import { setTradingMode } from '../api'

export const MODE_META = {
  paper:   { label: '模拟盘', short: '模拟', color: '#faad14', desc: '真实行情，不下真实单，使用虚拟余额' },
  testnet: { label: '测试网', short: '测试', color: '#13c2c2', desc: '在交易所测试网/Demo 下真实测试单，不动真实资金' },
  live:    { label: '实盘',   short: '实盘', color: '#ff4d4f', desc: '主网下达真实订单，动用真实资金' },
}

/**
 * 全局交易模式选择器。
 * props:
 *   mode      当前模式（'paper'|'testnet'|'live'），来自 snapshot.runner.trading_mode
 *   compact   true = 侧边栏紧凑样式（短标签、small）
 *   onChanged 切换成功回调，参数为后端返回的状态对象
 */
export default function ModeSwitcher({ mode = 'paper', compact = false, onChanged }) {
  const [loading, setLoading] = useState(false)

  const doSwitch = async (target, confirm_live = false) => {
    setLoading(true)
    try {
      const res = await setTradingMode(target, { confirm_live })
      const failed = res.data?.switch_result?.failed || []
      if (failed.length) {
        message.warning(`已切换到${MODE_META[target].label}，但以下交易所重连失败（请检查 API Key）：${failed.join(', ')}`)
      } else {
        message.success(`已切换到${MODE_META[target].label}模式`)
      }
      onChanged?.(res.data)
    } catch (e) {
      message.error(e?.response?.data?.detail || '切换失败')
    } finally {
      setLoading(false)
    }
  }

  const handleChange = (target) => {
    if (target === mode || loading) return
    if (target === 'live') {
      Modal.confirm({
        title: '切换到实盘模式',
        icon: <ExclamationCircleFilled style={{ color: '#ff4d4f' }} />,
        content: (
          <span>
            实盘模式会在<b style={{ color: '#ff4d4f' }}>主网下达真实订单、动用真实资金</b>。
            <br />切换后默认仍需在「策略」页开启<b>「允许实盘下单」总开关</b>，策略才会真正下单。
            <br />确认切换到实盘？
          </span>
        ),
        okText: '确认切换到实盘',
        okButtonProps: { danger: true },
        cancelText: '取消',
        onOk: () => doSwitch('live', true),
      })
    } else {
      doSwitch(target)
    }
  }

  const options = ['paper', 'testnet', 'live'].map(m => ({
    label: compact ? MODE_META[m].short : MODE_META[m].label,
    value: m,
  }))

  return (
    <Segmented
      size={compact ? 'small' : 'middle'}
      block={compact}
      value={mode}
      options={options}
      disabled={loading}
      onChange={handleChange}
      style={compact ? { fontSize: 11 } : undefined}
    />
  )
}
