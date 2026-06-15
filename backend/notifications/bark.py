import logging
import aiohttp
from backend.config.settings import settings

logger = logging.getLogger(__name__)


class BarkNotifier:

    @property
    def enabled(self) -> bool:
        return bool(settings.bark_device_key)

    async def send(self, title: str, body: str, sound: str = "default", level: str = "active"):
        if not self.enabled:
            return
        url = f"{settings.bark_server_url}/{settings.bark_device_key}/{title}/{body}"
        params = {"sound": sound, "level": level}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        body_text = await resp.text()
                        logger.warning(f"Bark 发送失败: {resp.status} {body_text}")
        except Exception as e:
            logger.error(f"Bark 异常: {e}")

    async def send_alert(self, title: str, body: str):
        await self.send(title, body, sound="alarm", level="timeSensitive")


bark = BarkNotifier()
