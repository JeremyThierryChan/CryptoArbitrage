from backend.notifications.telegram_bot import telegram
from backend.notifications.bark import bark


async def notify(message: str, is_alert: bool = False):
    """统一通知入口，同时推送 Telegram + Bark"""
    if is_alert:
        title = "🚨 套利警报"
        await telegram.send_alert(title, message)
        await bark.send_alert(title, message)
    else:
        await telegram.send(message)
        await bark.send("CryptoArbitrage", message)
