from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject


class SimpleDIMiddleware(BaseMiddleware):
    """Injects dispatcher context values into handler kwargs.

    aiogram 3 allows passing deps if they exist in dp context and handler signature.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        return await handler(event, data)