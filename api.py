from __future__ import annotations

from typing import Any

from .config import Settings


class WarEraAPI:
    """Small application adapter around the published ``warera-client`` SDK.

    All game reads go through the SDK's typed resource methods. This project does
    not call private endpoints, automate game actions, or try to bypass quotas.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            raise RuntimeError("WarEra API client has not been started")
        return self._client

    async def start(self) -> None:
        if self._client is not None:
            return
        try:
            from warera import WareraClient
        except ImportError as exc:  # pragma: no cover - installation guidance
            raise RuntimeError(
                "warera-client is missing. Install dependencies with: pip install -r requirements.txt"
            ) from exc
        self._client = WareraClient(
            api_key=self.settings.warera_api_key,
            timeout=self.settings.api_timeout_seconds,
        )
        await self._client.__aenter__()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def player(self, player_id: str) -> Any:
        return await self.client.user.get_by_id(player_id)

    async def country(self, country_id: str) -> Any:
        return await self.client.country.get(country_id)

    async def countries(self) -> dict[str, Any]:
        return await self.client.country.get_all()

    async def company(self, company_id: str) -> Any:
        return await self.client.company.get(company_id)

    async def player_companies(self, player_id: str) -> list[Any]:
        return await self.client.company.get_by_user(player_id)

    async def player_equipment(self, player_id: str) -> list[Any]:
        """Return the currently equipped gear exposed by the public inventory resource."""
        return await self.client.inventory.get_equipment(player_id)

    async def military_unit(self, mu_id: str) -> Any:
        return await self.client.mu.get(mu_id)

    async def map_data(self) -> Any:
        """Fetch the public world map topology and its current strategic overlays."""
        return await self.client.map.get_map_data()

    async def active_battles(self, country_id: str | None = None) -> list[Any]:
        if country_id:
            return await self.client.battle.get_active(country_id=country_id)
        return await self.client.battle.get_active()

    async def market_prices(self) -> dict[str, Any]:
        return await self.client.item_trading.get_prices()

    async def top_orders(self, item_code: str, limit: int = 10) -> list[Any]:
        return await self.client.item_trading.get_top_orders(item_code, limit=limit)

    @property
    def rate_limit_remaining(self) -> int | None:
        return self.client.rate_limit_remaining

    @property
    def rate_limit_total(self) -> int | None:
        return self.client.rate_limit_total
