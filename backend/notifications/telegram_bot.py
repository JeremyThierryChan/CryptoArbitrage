import logging
import aiohttp
from backend.config.settings import settings

logger = logging.getLogger(__name__)


class TelegramNotifier:

    def __init__(self):
        self.token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id

    @property
    def _base_url(self):
        return f"https://api.telegram.org/bot{self.token}"

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    async def send(self, message: str):
        if not self.enabled:
            return
        url = f"{self._base_url}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML",
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        logger.warning(f"Telegram 发送失败: {resp.status} {body}")
        except Exception as e:
            logger.error(f"Telegram 异常: {e}")

    async def send_alert(self, title: str, body: str):
        await self.send(f"<b>{title}</b>\n{body}")


telegram = TelegramNotifier()
