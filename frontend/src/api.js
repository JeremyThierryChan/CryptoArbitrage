import axios from 'axios'

const api = axios.create({ baseURL: '/api', timeout: 15000 })

export const getHealth = () => api.get('/health')
export const getExchanges = () => api.get('/exchanges')
export const toggleExchange = (id, enabled) => api.post(`/exchanges/${id}/toggle`, { enabled })
export const getBalance = (id) => api.get(`/exchanges/${id}/balance`)

export const getRunnerStatus = () => api.get('/strategies/status')
export const getSpreadCloseMode = () => api.get('/strategies/spread-close-mode')
export const setSpreadCloseMode = (mode) => api.post('/strategies/spread-close-mode', { mode })
export const startRunner = () => api.post('/strategies/start')
export const stopRunner = () => api.post('/strategies/stop')
export const setPositionSize = (position_size_pct, balance_imbalance_threshold, max_notional_usd = 0) =>
  api.post('/strategies/position-size', { position_size_pct, balance_imbalance_threshold, max_notional_usd })
export const toggleStrategy = (name, enabled) => api.post(`/strategies/${name}/toggle`, { enabled })

export const getActivePositions = () => api.get('/positions/active')
export const forceClosePosition = (trade_id) => api.post('/positions/close', { trade_id })
export const forceCloseAll = () => api.post('/positions/close-all')
export const clearHistory = () => api.delete('/positions/history')
export const getPositionHistory = (limit = 50) => api.get('/positions/history', { params: { limit } })
export const getStats = () => api.get('/positions/stats')
export const getPnlHistory = () => api.get('/positions/pnl-history')

export const getOrders = (params) => api.get('/orders', { params })
export const clearOrders = () => api.delete('/orders')

export const runBacktest = (data) => api.post('/backtest/run', data)

export const getSpreadStats = (symbol, exchange_a, exchange_b, days = 7) =>
  api.get('/opportunities/spread-stats', { params: { symbol, exchange_a, exchange_b, days } })

export const setCustomThreshold = (symbol, exchange_a, exchange_b, open_thr, close_thr) =>
  api.post('/opportunities/custom-threshold', { symbol, exchange_a, exchange_b, open_thr, close_thr })

export const deleteCustomThreshold = (symbol, exchange_a, exchange_b) =>
  api.delete('/opportunities/custom-threshold', { params: { symbol, exchange_a, exchange_b } })

export const listCustomThresholds = () => api.get('/opportunities/custom-thresholds')

export const getNasStatus = () => api.get('/opportunities/backfill/nas-status')
export const startBackfill = (days = 365, exchanges = null) =>
  api.post('/opportunities/backfill/start', { days, exchanges })
export const stopBackfill = () => api.post('/opportunities/backfill/stop')
export const getBackfillStatus = () => api.get('/opportunities/backfill/status')

export const setRiskParams = (max_loss_pct, max_hold_hours) =>
  api.post('/strategies/risk-params', { max_loss_pct, max_hold_hours })

export const getScanParams = () => api.get('/strategies/scan-params')
export const setScanParams = (min_spread_pct) =>
  api.post('/strategies/scan-params', { min_spread_pct })

export const getGradientParams = () => api.get('/strategies/gradient-params')
export const setGradientParams = (data) => api.post('/strategies/gradient-params', data)

export const getNotificationConfig = () => api.get('/settings/notifications')
export const saveNotificationConfig = (data) => api.post('/settings/notifications', data)
export const testNotification = () => api.post('/settings/notifications/test')

export const getFeedHealth = () => api.get('/market-data/feed-health')

export const getTradingMode = () => api.get('/strategies/trading-mode')
export const setTradingMode = (mode, { confirm_live = false, initial_balance_usd = 0 } = {}) =>
  api.post('/strategies/trading-mode', { mode, confirm_live, initial_balance_usd })
export const armLiveTrading = (armed) => api.post('/strategies/live-arm', { armed })

export const getPaperMode   = () => api.get('/strategies/paper-mode')
export const setPaperMode   = (enabled, initial_balance_usd, reset_balances = false) =>
  api.post('/strategies/paper-mode', { enabled, initial_balance_usd, reset_balances })
export const resetPaperMode = () => api.post('/strategies/paper-reset')
export const rebalancePaper = () => api.post('/strategies/paper-rebalance')

export default api
