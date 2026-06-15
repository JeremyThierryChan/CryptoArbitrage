import math
from backend.backtesting.engine import BacktestResult


def compute_metrics(result: BacktestResult, initial_capital: float = 10.0) -> dict:
    trades = result.trades
    equity = result.equity_curve

    if not trades:
        return {"error": "无交易记录"}

    total_trades = len(trades)
    wins = [t for t in trades if t.pnl_usd > 0]
    losses = [t for t in trades if t.pnl_usd <= 0]

    win_rate = len(wins) / total_trades if total_trades else 0
    avg_win = sum(t.pnl_usd for t in wins) / len(wins) if wins else 0
    avg_loss = sum(t.pnl_usd for t in losses) / len(losses) if losses else 0
    total_pnl = sum(t.pnl_usd for t in trades)
    total_fee = sum(t.fee_usd for t in trades)

    # 最大回撤
    peak = initial_capital
    max_drawdown = 0.0
    for v in equity:
        if v > peak:
            peak = v
        dd = (peak - v) / peak if peak > 0 else 0
        max_drawdown = max(max_drawdown, dd)

    # Sharpe（简化，假设无风险利率=0）
    if len(equity) > 1:
        returns = [(equity[i] - equity[i - 1]) / equity[i - 1] for i in range(1, len(equity))]
        mean_r = sum(returns) / len(returns)
        std_r = math.sqrt(sum((r - mean_r) ** 2 for r in returns) / len(returns)) if len(returns) > 1 else 0
        sharpe = (mean_r / std_r * math.sqrt(8760)) if std_r > 0 else 0  # 年化（按小时）
    else:
        sharpe = 0

    final_equity = equity[-1] if equity else initial_capital
    total_return_pct = (final_equity - initial_capital) / initial_capital * 100

    return {
        "total_trades": total_trades,
        "win_rate": round(win_rate * 100, 2),
        "avg_win_usd": round(avg_win, 4),
        "avg_loss_usd": round(avg_loss, 4),
        "profit_factor": round(abs(avg_win / avg_loss), 3) if avg_loss != 0 else 0,
        "total_pnl_usd": round(total_pnl, 4),
        "total_fee_usd": round(total_fee, 4),
        "net_pnl_usd": round(total_pnl - total_fee, 4),
        "max_drawdown_pct": round(max_drawdown * 100, 2),
        "sharpe_ratio": round(sharpe, 3),
        "initial_capital": initial_capital,
        "final_equity": round(final_equity, 4),
        "total_return_pct": round(total_return_pct, 2),
    }
