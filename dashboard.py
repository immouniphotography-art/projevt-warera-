from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .api import WarEraAPI
from .config import Settings
from .database import Database
from .formatting import getv, model_dict

settings = Settings.from_env()
db = Database(settings.database_path)
db.initialize()
api = WarEraAPI(settings)
BASE_DIR = Path(__file__).resolve().parent


def build_game_links() -> list[dict[str, str]]:
    """Official game shortcuts, with personal pages filled from .env IDs."""
    links = [
        {"label": "الخريطة الاستراتيجية WarEra+", "url": "https://wareraplus.vercel.app/", "description": "خريطة العالم والتحليل الاستراتيجي"},
        {"label": "المعارك", "url": "https://app.warera.io/battles", "description": "قائمة المعارك داخل اللعبة"},
        {"label": "السوق", "url": "https://app.warera.io/market", "description": "أسعار السوق والعروض"},
        {"label": "الشركات والعمل", "url": "https://app.warera.io/companies", "description": "الشركات والإنتاج والعمل"},
    ]
    if settings.warera_user_id:
        links.append({
            "label": "مخزون حسابي",
            "url": f"https://app.warera.io/user/{settings.warera_user_id}/inventory",
            "description": "الأسلحة والمعدات والموارد في حسابك",
        })
    if settings.warera_country_id:
        links.append({
            "label": "دولتي",
            "url": f"https://app.warera.io/country/{settings.warera_country_id}",
            "description": "صفحة الدولة التي تنتمي إليها",
        })
    if settings.warera_mu_id:
        links.append({
            "label": "وحدتي العسكرية",
            "url": f"https://app.warera.io/mu/{settings.warera_mu_id}",
            "description": "صفحة الوحدة العسكرية",
        })
    links.append({"label": "الدردشة", "url": "https://app.warera.io/chat", "description": "الدردشة داخل اللعبة"})
    return links

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _api_start_error
    try:
        await api.start()
        _api_start_error = None
    except Exception as exc:
        # Keep local shortcuts and the dashboard available if dependencies or API
        # connectivity are not ready yet. API-backed panels will report the issue.
        _api_start_error = type(exc).__name__
    try:
        yield
    finally:
        await api.close()


app = FastAPI(title="WarEra Assistant", version="0.3.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# The world topology is large (roughly 2.7 MB). Keep it in memory to avoid
# downloading the complete map on every browser refresh.
_MAP_CACHE_TTL_SECONDS = 15 * 60
_map_cache: dict[str, Any] | None = None
_map_cache_at = 0.0
_map_cache_lock = asyncio.Lock()
_api_start_error: str | None = None


@app.get("/", response_class=HTMLResponse)
async def home(request: Request) -> Any:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "summary": db.summary(),
            "watch_entries": db.list_watch_entries()[:100],
            "changes": db.list_changes(limit=25),
            "api_key_configured": bool(settings.warera_api_key),
            "monitor_interval": settings.watch_interval_seconds,
            "game_links": build_game_links(),
            "personal_ids": {
                "user_id": settings.warera_user_id,
                "country_id": settings.warera_country_id,
                "mu_id": settings.warera_mu_id,
            },
        },
    )


@app.get("/map", response_class=HTMLResponse)
async def world_map(request: Request) -> Any:
    return templates.TemplateResponse(
        request=request,
        name="world_map.html",
        context={
            "api_key_configured": bool(settings.warera_api_key),
            "country_id": settings.warera_country_id,
            "game_links": build_game_links(),
        },
    )


@app.get("/api/map")
async def game_map(refresh: bool = False) -> dict[str, Any]:
    """Return WarEra's public TopoJSON map and dynamic strategic overlays."""
    global _map_cache, _map_cache_at
    now = time.monotonic()
    if not refresh and _map_cache is not None and now - _map_cache_at < _MAP_CACHE_TTL_SECONDS:
        return {**_map_cache, "cached": True}

    async with _map_cache_lock:
        now = time.monotonic()
        if not refresh and _map_cache is not None and now - _map_cache_at < _MAP_CACHE_TTL_SECONDS:
            return {**_map_cache, "cached": True}
        try:
            payload = model_dict(await api.map_data())
            if not payload.get("map"):
                raise RuntimeError("WarEra returned an empty map topology")
            _map_cache = payload
            _map_cache_at = time.monotonic()
            return {**payload, "cached": False}
        except Exception as exc:
            if _map_cache is not None:
                # Keep the previously fetched map usable during a temporary API outage.
                return {**_map_cache, "cached": True, "stale": True, "refresh_error": type(exc).__name__}
            raise HTTPException(
                status_code=502,
                detail=f"Could not load the WarEra world map: {type(exc).__name__}. Check API connectivity and try again.",
            ) from exc


@app.get("/api/personal/overview")
async def personal_overview() -> dict[str, Any]:
    """Fetch a compact read-only summary for the user's configured game IDs."""
    result: dict[str, Any] = {"configured": bool(settings.warera_user_id)}
    if not settings.warera_user_id:
        return {**result, "message": "Set WARERA_USER_ID in .env to enable this panel."}

    async def safe_call(key: str, awaitable: Any) -> None:
        try:
            result[key] = model_dict(await awaitable) if key not in {"equipment", "companies"} else [model_dict(x) for x in await awaitable]
        except Exception as exc:
            result.setdefault("errors", {})[key] = type(exc).__name__

    calls = [safe_call("profile", api.player(settings.warera_user_id))]
    calls.append(safe_call("equipment", api.player_equipment(settings.warera_user_id)))
    calls.append(safe_call("companies", api.player_companies(settings.warera_user_id)))
    if settings.warera_country_id:
        calls.append(safe_call("country", api.country(settings.warera_country_id)))
    if settings.warera_mu_id:
        calls.append(safe_call("military_unit", api.military_unit(settings.warera_mu_id)))
    await asyncio.gather(*calls)
    return result


@app.get("/api/health")
async def health() -> dict[str, Any]:
    summary = db.summary()
    return {
        "status": "ok" if _api_start_error is None else "degraded",
        "version": "0.3.0",
        "api_key_configured": bool(settings.warera_api_key),
        "api_available": _api_start_error is None,
        "api_start_error": _api_start_error,
        "rate_limit_remaining": api.rate_limit_remaining if _api_start_error is None else None,
        "rate_limit_total": api.rate_limit_total if _api_start_error is None else None,
        **summary,
    }


@app.get("/api/watchlist")
async def watchlist(guild_id: str | None = None) -> list[dict[str, Any]]:
    return db.list_watch_entries(guild_id)


@app.get("/api/changes")
async def changes(guild_id: str | None = None, player_id: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
    return [row.__dict__ for row in db.list_changes(guild_id=guild_id, player_id=player_id, limit=limit)]


@app.get("/api/player/{player_id}")
async def player(player_id: str) -> dict[str, Any]:
    try:
        profile = await api.player(player_id)
        return model_dict(profile)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WarEra API request failed: {type(exc).__name__}") from exc


@app.get("/api/country/{country_id}/diplomacy")
async def diplomacy(country_id: str) -> dict[str, Any]:
    try:
        item = await api.country(country_id)
        countries = await api.countries()
        allies = getv(item, "allies", default=[]) or []
        wars = getv(item, "wars_with", default=[]) or []

        def describe(ids: list[str]) -> list[dict[str, str]]:
            output = []
            for entity_id in ids:
                entity = countries.get(entity_id)
                output.append({"id": entity_id, "name": str(getv(entity, "name", default=entity_id))})
            return output

        return {
            "country": {"id": country_id, "name": getv(item, "name"), "money": getv(item, "money"), "alliance_id": getv(item, "alliance_id")},
            "allies": describe(allies),
            "wars_with": describe(wars),
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WarEra API request failed: {type(exc).__name__}") from exc


@app.get("/api/battles")
async def battles(country_id: str | None = None) -> list[dict[str, Any]]:
    try:
        return [model_dict(item) for item in await api.active_battles(country_id)]
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WarEra API request failed: {type(exc).__name__}") from exc


@app.get("/api/market")
async def market(item_code: str | None = None) -> dict[str, Any]:
    try:
        prices = await api.market_prices()
        if item_code:
            value = prices.get(item_code)
            if value is None:
                raise HTTPException(status_code=404, detail="Item code not found")
            return {"item_code": item_code, "data": model_dict(value)}
        return {code: model_dict(value) for code, value in prices.items()}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WarEra API request failed: {type(exc).__name__}") from exc
