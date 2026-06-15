import React, { useEffect, useState } from 'react'
import {
  Card, Form, Input, Button, Table, Tag, Typography,
  message, Popconfirm, Switch, Alert, Tooltip, Row, Col, Divider, Space, Badge,
} from 'antd'
import {
  KeyOutlined, SaveOutlined, DeleteOutlined,
  EyeInvisibleOutlined, ExperimentOutlined, CheckCircleOutlined,
  GlobalOutlined,
} from '@ant-design/icons'
import axios from 'axios'
import { getNotificationConfig, saveNotificationConfig, testNotification } from '../api'

const { Title, Text, Paragraph } = Typography

const api = {
  list: () => axios.get('/api/settings/apikeys'),
  save: (id, data) => axios.post(`/api/settings/apikeys/${id}`, data),
  del: (id) => axios.delete(`/api/settings/apikeys/${id}`),
  getMode: () => axios.get('/api/settings/market-data-mode'),
  setMode: (enabled) => axios.post('/api/settings/market-data-mode', { enabled }),
}

// 需要 passphrase 的交易所
const NEED_PASSPHRASE = new Set(['okx', 'bitget', 'kucoin'])
// 支持测试网的交易所
const TESTNET_SUPPORTED = new Set(['binance', 'bybit', 'okx'])

export default function Settings() {
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(false)
  const [editing, setEditing] = useState(null)   // 当前展开编辑的交易所 id
  const [saving, setSaving] = useState(false)
  const [form] = Form.useForm()

  // 真实行情模式状态
  const [realMode, setRealMode] = useState(false)
  const [modeLoading, setModeLoading] = useState(false)
  const [modeSwitching, setModeSwitching] = useState(false)

  // 通知配置
  const [notifConfig, setNotifConfig] = useState({})
  const [notifForm] = Form.useForm()
  const [notifSaving, setNotifSaving] = useState(false)
  const [notifTesting, setNotifTesting] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const [keysRes, modeRes, notifRes] = await Promise.all([
        api.list(), api.getMode(), getNotificationConfig(),
      ])
      setRecords(keysRes.data)
      setRealMode(modeRes.data.real_market_data_mode)
      setNotifConfig(notifRes.data)
      notifForm.setFieldsValue({
        telegram_chat_id: notifRes.data.telegram_chat_id || '',
        bark_server_url:  notifRes.data.bark_server_url || 'https://api.day.app',
      })
    } finally {
      setLoading(false)
    }
  }

  const handleModeToggle = async (checked) => {
    setModeSwitching(true)
    try {
      const r = await api.setMode(checked)
      setRealMode(r.data.real_market_data_mode)
      message.success(r.data.message)
    } catch (e) {
      message.error(e.response?.data?.detail || '切换失败，请检查交易所连接状态')
    } finally {
      setModeSwitching(false)
    }
  }

  useEffect(() => { load() }, [])

  const startEdit = (record) => {
    setEditing(record.exchange)
    form.setFieldsValue({
      api_key: '',
      api_secret: '',
      passphrase: '',
      is_testnet_key: record.is_testnet_key ?? true,
    })
  }

  const handleSave = async (values) => {
    if (!values.api_key || !values.api_secret) {
      message.error('API Key 和 Secret 不能为空')
      return
    }
    setSaving(true)
    try {
      const r = await api.save(editing, {
        api_key: values.api_key,
        api_secret: values.api_secret,
        passphrase: values.passphrase || '',
        is_testnet_key: values.is_testnet_key,
      })
      message.success(r.data.message)
      setEditing(null)
      form.resetFields()
      await load()
    } catch (e) {
      message.error(e.response?.data?.detail || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (id) => {
    try {
      await api.del(id)
      message.success(`${id} API Key 已删除`)
      await load()
    } catch (e) {
      message.error(e.response?.data?.detail || '删除失败')
    }
  }

  const columns = [
    {
      title: '交易所', dataIndex: 'label', key: 'label', width: 110,
      render: (v, r) => <Text strong>{v}</Text>,
    },
    {
      title: 'API Key', key: 'key', width: 200,
      render: (_, r) => r.has_key
        ? <Text code style={{ color: '#52c41a' }}>{r.api_key_masked}</Text>
        : <Text type="secondary">未录入</Text>,
    },
    {
      title: 'Secret', key: 'secret', width: 80,
      render: (_, r) => r.has_secret
        ? <Tag color="green" icon={<EyeInvisibleOutlined />}>已设置</Tag>
        : <Tag>未设置</Tag>,
    },
    {
      title: 'Passphrase', key: 'pass', width: 100,
      render: (_, r) => !NEED_PASSPHRASE.has(r.exchange)
        ? <Text type="secondary" style={{ fontSize: 12 }}>不需要</Text>
        : r.has_passphrase
          ? <Tag color="green" icon={<EyeInvisibleOutlined />}>已设置</Tag>
          : <Tag>未设置</Tag>,
    },
    {
      title: '类型', key: 'type', width: 100,
      render: (_, r) => r.has_key
        ? (r.is_testnet_key
          ? <Tag color="gold" icon={<ExperimentOutlined />}>测试网 Key</Tag>
          : <Tag color="red">正式盘 Key</Tag>)
        : '-',
    },
    {
      title: '更新时间', dataIndex: 'updated_at', key: 'updated_at', width: 160,
      render: v => v ? v.slice(0, 16).replace('T', ' ') : '-',
    },
    {
      title: '操作', key: 'action', width: 140,
      render: (_, r) => (
        <div style={{ display: 'flex', gap: 8 }}>
          <Button
            size="small"
            icon={<KeyOutlined />}
            onClick={() => startEdit(r)}
            type={editing === r.exchange ? 'primary' : 'default'}
          >
            {r.has_key ? '修改' : '录入'}
          </Button>
          {r.has_key && (
            <Popconfirm
              title="确认删除此交易所的 API Key？"
              onConfirm={() => handleDelete(r.exchange)}
              okText="删除" cancelText="取消" okType="danger"
            >
              <Button size="small" danger icon={<DeleteOutlined />} />
            </Popconfirm>
          )}
        </div>
      ),
    },
  ]

  const editingRecord = records.find(r => r.exchange === editing)

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>API Key 管理</Title>

      {/* ── 真实行情模式 ── */}
      <Card
        style={{
          marginBottom: 20,
          border: realMode ? '1px solid #52c41a' : '1px solid #303030',
          background: realMode ? 'rgba(82,196,26,0.06)' : '#1a1a1a',
          transition: 'all 0.3s',
        }}
      >
        <Row align="middle" gutter={24} wrap={false}>
          <Col flex="none">
            <div style={{
              width: 48, height: 48, borderRadius: 12,
              background: realMode ? 'rgba(82,196,26,0.15)' : 'rgba(255,255,255,0.06)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 22, transition: 'all 0.3s',
            }}>
              {realMode ? '🌐' : '🧪'}
            </div>
          </Col>
          <Col flex="auto">
            <Space direction="vertical" size={2} style={{ width: '100%' }}>
              <Space align="center" size={8}>
                <Text strong style={{ fontSize: 15 }}>行情数据来源</Text>
                {realMode
                  ? <Tag color="success" icon={<GlobalOutlined />}>真实主网行情</Tag>
                  : <Tag color="gold" icon={<ExperimentOutlined />}>测试网行情</Tag>
                }
              </Space>
              <Text type="secondary" style={{ fontSize: 12 }}>
                {realMode
                  ? '当前使用主网公开 API 获取真实市场价格（只读，不下单），下单仍走测试网账号，完全安全。'
                  : '当前使用测试网行情（价格为模拟值，与真实市场无关）。开启后可看到真实套利机会。'}
              </Text>
            </Space>
          </Col>
          <Col flex="none">
            <Space direction="vertical" align="center" size={4}>
              <Switch
                checked={realMode}
                onChange={handleModeToggle}
                loading={modeSwitching}
                checkedChildren="真实行情"
                unCheckedChildren="测试行情"
                style={{ minWidth: 90 }}
              />
              <Text type="secondary" style={{ fontSize: 11 }}>
                {modeSwitching ? '切换中…' : (realMode ? '点击关闭' : '点击开启')}
              </Text>
            </Space>
          </Col>
        </Row>

        {realMode && (
          <Alert
            type="success" showIcon style={{ marginTop: 12 }}
            message="真实行情模式已启用"
            description={
              <span>
                价格数据来自 <Text code>Binance</Text>、<Text code>OKX</Text>、<Text code>Bybit</Text> 主网公开接口（无需 API Key）。
                套利机会页面将展示真实价差，帮助验证策略有效性。
                <strong>所有下单操作仍走测试网，不会有任何真实资金损失。</strong>
              </span>
            }
          />
        )}
      </Card>

      <Divider style={{ margin: '20px 0 16px' }} />

      {/* ── 通知配置 ── */}
      <Title level={5} style={{ marginBottom: 12 }}>消息通知配置</Title>
      <Card style={{ marginBottom: 20 }}>
        <Row gutter={[0, 4]} style={{ marginBottom: 12 }} align="middle">
          <Col flex="auto">
            <Space size={8}>
              <Badge status={notifConfig.telegram_bot_token_set ? 'success' : 'default'} />
              <Text strong>Telegram</Text>
              {notifConfig.telegram_bot_token_set
                ? <Tag color="green">已配置 ({notifConfig.telegram_bot_token_masked})</Tag>
                : <Tag>未配置</Tag>}
            </Space>
            <span style={{ marginLeft: 24 }}>
              <Badge status={notifConfig.bark_device_key_set ? 'success' : 'default'} />
              <Text strong style={{ marginLeft: 8 }}>Bark</Text>
              {notifConfig.bark_device_key_set
                ? <Tag color="green" style={{ marginLeft: 8 }}>已配置 ({notifConfig.bark_device_key_masked})</Tag>
                : <Tag style={{ marginLeft: 8 }}>未配置</Tag>}
            </span>
          </Col>
          <Col>
            <Button
              loading={notifTesting}
              onClick={async () => {
                setNotifTesting(true)
                try {
                  const r = await testNotification()
                  if (r.data.sent) message.success('测试通知已发送，请检查你的 Telegram / Bark')
                  else message.warning('发送失败：' + (r.data.error || '未配置通知渠道'))
                } catch { message.error('请求失败') }
                finally { setNotifTesting(false) }
              }}
            >
              发送测试通知
            </Button>
          </Col>
        </Row>

        <Form form={notifForm} layout="vertical"
          onFinish={async (vals) => {
            setNotifSaving(true)
            try {
              const body = {}
              if (vals.telegram_bot_token) body.telegram_bot_token = vals.telegram_bot_token
              if (vals.telegram_chat_id !== undefined) body.telegram_chat_id = vals.telegram_chat_id
              if (vals.bark_device_key) body.bark_device_key = vals.bark_device_key
              if (vals.bark_server_url !== undefined) body.bark_server_url = vals.bark_server_url
              await saveNotificationConfig(body)
              message.success('通知配置已保存并即时生效')
              notifForm.setFieldsValue({ telegram_bot_token: '', bark_device_key: '' })
              const r = await getNotificationConfig()
              setNotifConfig(r.data)
            } catch { message.error('保存失败') }
            finally { setNotifSaving(false) }
          }}
        >
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item name="telegram_bot_token" label="Telegram Bot Token（留空=不修改）">
                <Input.Password placeholder={notifConfig.telegram_bot_token_set ? '已设置，粘贴新 Token 以更新' : '从 @BotFather 获取'} autoComplete="off" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="telegram_chat_id" label="Telegram Chat ID">
                <Input placeholder="你的 User ID 或 Group ID（如 12345678）" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="bark_device_key" label="Bark Device Key（留空=不修改）">
                <Input.Password placeholder={notifConfig.bark_device_key_set ? '已设置，粘贴新 Key 以更新' : '从 Bark App 复制'} autoComplete="off" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="bark_server_url" label="Bark 服务器地址">
                <Input placeholder="https://api.day.app" />
              </Form.Item>
            </Col>
          </Row>
          <Button type="primary" htmlType="submit" loading={notifSaving}>保存通知配置</Button>
        </Form>
      </Card>

      <Divider style={{ margin: '0 0 16px' }} />
      <Title level={5} style={{ marginBottom: 12 }}>API Key 管理</Title>

      <Alert
        type="info" showIcon
        message="API Key 存储在本地 SQLite 数据库（Docker 命名卷），不上传不共享，Secret 从不明文返回给前端。"
        description={
          <span>
            优先级：<Text code>数据库录入 Key</Text> &gt; <Text code>.env 文件</Text>。
            保存后自动重连交易所，无需重启容器。
          </span>
        }
        style={{ marginBottom: 16 }}
      />

      {/* 编辑表单 */}
      {editing && editingRecord && (
        <Card
          title={
            <span>
              <KeyOutlined style={{ marginRight: 8, color: '#1677ff' }} />
              录入 {editingRecord.label} API Key
              {TESTNET_SUPPORTED.has(editing) && (
                <Tag color="gold" style={{ marginLeft: 12 }} icon={<ExperimentOutlined />}>
                  支持测试网
                </Tag>
              )}
            </span>
          }
          style={{ marginBottom: 16, border: '1px solid #1677ff' }}
          extra={<Button size="small" onClick={() => { setEditing(null); form.resetFields() }}>取消</Button>}
        >
          <Form form={form} layout="vertical" onFinish={handleSave}>
            <Row gutter={16}>
              <Col xs={24} md={12}>
                <Form.Item
                  name="api_key"
                  label="API Key"
                  rules={[{ required: true, message: '请输入 API Key' }]}
                >
                  <Input.Password
                    placeholder="粘贴 API Key"
                    iconRender={() => null}
                    autoComplete="off"
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  name="api_secret"
                  label="API Secret"
                  rules={[{ required: true, message: '请输入 API Secret' }]}
                >
                  <Input.Password
                    placeholder="粘贴 API Secret"
                    iconRender={() => null}
                    autoComplete="off"
                  />
                </Form.Item>
              </Col>
              {NEED_PASSPHRASE.has(editing) && (
                <Col xs={24} md={12}>
                  <Form.Item name="passphrase" label="Passphrase">
                    <Input.Password
                      placeholder="粘贴 Passphrase"
                      iconRender={() => null}
                      autoComplete="off"
                    />
                  </Form.Item>
                </Col>
              )}
              {TESTNET_SUPPORTED.has(editing) && (
                <Col xs={24} md={12}>
                  <Form.Item
                    name="is_testnet_key"
                    label="这是测试网 Key？"
                    valuePropName="checked"
                  >
                    <Switch
                      checkedChildren="测试网 Key"
                      unCheckedChildren="正式盘 Key"
                    />
                  </Form.Item>
                </Col>
              )}
            </Row>

            {editing === 'okx' && (
              <Alert
                type="warning" showIcon style={{ marginBottom: 12 }}
                message="OKX Demo 模拟盘使用正式账号的 Key，在 OKX App 内开启「模拟盘」即可，无需单独申请 Key。is_testnet_key 开关控制是否加模拟盘请求头。"
              />
            )}
            {(editing === 'binance' || editing === 'bybit') && (
              <Alert
                type="info" showIcon style={{ marginBottom: 12 }}
                message={
                  editing === 'binance'
                    ? '测试网 Key 请在 testnet.binancefuture.com 注册并申请（GitHub 登录即可）'
                    : '测试网 Key 请在 testnet.bybit.com 注册并申请'
                }
              />
            )}

            <Form.Item style={{ marginBottom: 0 }}>
              <Button
                type="primary"
                htmlType="submit"
                icon={<SaveOutlined />}
                loading={saving}
              >
                保存并连接
              </Button>
            </Form.Item>
          </Form>
        </Card>
      )}

      {/* 交易所列表 */}
      <Card>
        <Table
          loading={loading}
          dataSource={records}
          rowKey="exchange"
          columns={columns}
          pagination={false}
          size="middle"
          expandable={{
            expandedRowRender: r => (
              <div style={{ padding: '8px 16px', color: '#999', fontSize: 12 }}>
                {TESTNET_SUPPORTED.has(r.exchange) ? (
                  <>
                    <Text type="secondary">测试网注册：</Text>
                    {r.exchange === 'binance' && <a href="https://testnet.binancefuture.com" target="_blank" rel="noreferrer"> testnet.binancefuture.com</a>}
                    {r.exchange === 'bybit' && <a href="https://testnet.bybit.com" target="_blank" rel="noreferrer"> testnet.bybit.com</a>}
                    {r.exchange === 'okx' && <span> OKX App → 头像 → 模拟盘 → 开启，然后在 API 管理中创建 Key</span>}
                  </>
                ) : (
                  <Text type="secondary">该交易所暂不支持测试网，请使用正式账号 Key</Text>
                )}
              </div>
            ),
          }}
        />
      </Card>

      <Divider />
      <Paragraph type="secondary" style={{ fontSize: 12 }}>
        💡 .env 文件中的 Key 仍然有效，数据库 Key 优先级更高。
        如需切回 .env Key，删除数据库对应记录即可。
      </Paragraph>
    </div>
  )
}
