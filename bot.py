from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from .api import WarEraAPI
from .config import Settings
from .database import Database
from .formatting import FIELD_LABELS, getv, number
from .monitor import PlayerMonitor

log = logging.getLogger(__name__)


class AssistantBot(commands.Bot):
    def __init__(self, api: WarEraAPI, db: Database, settings: Settings):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(command_prefix="!", intents=intents)
        self.settings = settings
        self.monitor = PlayerMonitor(api, db, self, settings.watch_interval_seconds)

    async def setup_hook(self) -> None:
        if self.settings.test_guild_id:
            guild = discord.Object(id=self.settings.test_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            log.info("Slash commands synced to test guild %s", self.settings.test_guild_id)
        else:
            await self.tree.sync()
            log.info("Global slash commands synced")

    async def close(self) -> None:
        await self.monitor.stop()
        await super().close()


def _guild_id(interaction: discord.Interaction) -> str | None:
    return str(interaction.guild_id) if interaction.guild_id else None


def _require_guild(interaction: discord.Interaction) -> str | None:
    guild_id = _guild_id(interaction)
    if guild_id is None:
        return None
    return guild_id


def _add_field(embed: discord.Embed, name: str, value: Any, *, inline: bool = True) -> None:
    rendered = number(value)
    if len(rendered) > 1000:
        rendered = rendered[:997] + "..."
    embed.add_field(name=name[:256], value=rendered or "—", inline=inline)


def create_bot(api: WarEraAPI, db: Database, settings: Settings) -> commands.Bot:
    bot = AssistantBot(api, db, settings)
    monitor = bot.monitor

    @bot.event
    async def on_ready() -> None:
        log.info("Discord bot connected as %s", bot.user)
        monitor.start()

    @bot.tree.command(name="player", description="Show a WarEra player profile by player ID")
    @app_commands.describe(player_id="WarEra player ID")
    async def player(interaction: discord.Interaction, player_id: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            profile = await api.player(player_id.strip())
            username = str(getv(profile, "username", default=player_id))
            embed = discord.Embed(
                title=f"Player · {username}",
                url=f"https://app.warera.io/user/{player_id}",
                color=discord.Color.blurple(),
            )
            avatar = getv(profile, "avatar_url")
            if avatar:
                embed.set_thumbnail(url=str(avatar))
            _add_field(embed, "Player ID", getv(profile, "id", default=player_id))
            _add_field(embed, "Country ID", getv(profile, "country"))
            _add_field(embed, "Military unit ID", getv(profile, "mu"))
            _add_field(embed, "Level", getv(profile, "leveling", "level"))
            _add_field(embed, "Military rank", getv(profile, "military_rank"))
            _add_field(embed, "Estimated wealth", getv(profile, "stats", "estimated_wealth"))
            _add_field(embed, "Damage count", getv(profile, "stats", "damages_count"))
            _add_field(embed, "Wealth rank", getv(profile, "rankings", "user_wealth", "rank"))
            _add_field(embed, "Active", getv(profile, "is_active"))
            embed.set_footer(text="Unofficial read-only assistant · data from WarEra API")
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Player lookup failed for %s", player_id)
            await interaction.followup.send(f"Could not load this player: `{type(exc).__name__}`. Check the ID or API access.", ephemeral=True)

    @bot.tree.command(name="compare", description="Compare two WarEra player profiles")
    @app_commands.describe(player_a="First player ID", player_b="Second player ID")
    async def compare(interaction: discord.Interaction, player_a: str, player_b: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            first, second = await asyncio.gather(api.player(player_a.strip()), api.player(player_b.strip()))
            name_a = str(getv(first, "username", default=player_a))
            name_b = str(getv(second, "username", default=player_b))
            embed = discord.Embed(title="Player comparison", color=discord.Color.blurple())
            embed.description = f"**{name_a}** (`{player_a}`)  vs  **{name_b}** (`{player_b}`)"
            metrics = [
                ("Level", ("leveling", "level")),
                ("Military rank", ("military_rank",)),
                ("Estimated wealth", ("stats", "estimated_wealth")),
                ("Damage count", ("stats", "damages_count")),
                ("Wealth rank", ("rankings", "user_wealth", "rank")),
                ("Damage rank", ("rankings", "user_damages", "rank")),
            ]
            for label, path in metrics:
                value_a = getv(first, *path)
                value_b = getv(second, *path)
                embed.add_field(name=label, value=f"**{number(value_a)}**  |  **{number(value_b)}**", inline=True)
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Player comparison failed")
            await interaction.followup.send(f"Could not compare these players: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="company", description="Show a WarEra company by company ID")
    @app_commands.describe(company_id="WarEra company ID")
    async def company(interaction: discord.Interaction, company_id: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            item = await api.company(company_id.strip())
            title = str(getv(item, "name", default=f"Company {company_id}"))
            embed = discord.Embed(title=f"Company · {title}", color=discord.Color.gold())
            _add_field(embed, "Company ID", getv(item, "id", default=company_id))
            _add_field(embed, "Owner ID", getv(item, "owner_id"))
            _add_field(embed, "Country ID", getv(item, "country_id"))
            _add_field(embed, "Region ID", getv(item, "region_id"))
            _add_field(embed, "Type", getv(item, "type"))
            _add_field(embed, "Quality", getv(item, "quality"))
            _add_field(embed, "Employees", getv(item, "employees", default=getv(item, "worker_count")))
            _add_field(embed, "Production", getv(item, "production"))
            _add_field(embed, "Estimated value", getv(item, "estimated_value"))
            _add_field(embed, "Hiring", getv(item, "is_hiring"))
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Company lookup failed for %s", company_id)
            await interaction.followup.send(f"Could not load this company: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="companies", description="List the companies owned by a player")
    @app_commands.describe(player_id="WarEra player ID")
    async def companies(interaction: discord.Interaction, player_id: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            items = await api.player_companies(player_id.strip())
            embed = discord.Embed(title=f"Companies · player {player_id}", color=discord.Color.gold())
            if not items:
                embed.description = "No companies were returned for this player."
            for item in items[:12]:
                title = str(getv(item, "name", default=getv(item, "id", default="Company")))
                details = (
                    f"ID: `{getv(item, 'id', default='—')}`\n"
                    f"Type: {getv(item, 'type', default='—')} · Quality: {getv(item, 'quality', default='—')}\n"
                    f"Employees: {getv(item, 'employees', default=getv(item, 'worker_count', default='—'))} · Production: {getv(item, 'production', default='—')}"
                )
                embed.add_field(name=title[:256], value=details[:1024], inline=False)
            if len(items) > 12:
                embed.set_footer(text=f"Showing 12 of {len(items)} companies")
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Company list failed for player %s", player_id)
            await interaction.followup.send(f"Could not load companies: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="country", description="Show country details and diplomatic relations")
    @app_commands.describe(country_id="WarEra country ID")
    async def country(interaction: discord.Interaction, country_id: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            item = await api.country(country_id.strip())
            title = str(getv(item, "name", default=f"Country {country_id}"))
            embed = discord.Embed(title=f"Country · {title}", color=discord.Color.teal())
            _add_field(embed, "Country ID", getv(item, "id", default=country_id))
            _add_field(embed, "Treasury", getv(item, "money"))
            _add_field(embed, "Population", getv(item, "current_population"))
            _add_field(embed, "Development", getv(item, "development"))
            _add_field(embed, "Alliance ID", getv(item, "alliance_id"))
            allies = getv(item, "allies", default=[]) or []
            wars = getv(item, "wars_with", default=[]) or []
            embed.add_field(name=f"Allies ({len(allies)})", value="\n".join(f"• `{x}`" for x in allies[:12]) or "—", inline=False)
            embed.add_field(name=f"Wars with ({len(wars)})", value="\n".join(f"• `{x}`" for x in wars[:12]) or "—", inline=False)
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Country lookup failed for %s", country_id)
            await interaction.followup.send(f"Could not load this country: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="battles", description="List active battles, optionally filtered by country")
    @app_commands.describe(country_id="Optional country ID")
    async def battles(interaction: discord.Interaction, country_id: str | None = None) -> None:
        await interaction.response.defer(thinking=True)
        try:
            items = await api.active_battles(country_id.strip() if country_id else None)
            embed = discord.Embed(title="Active WarEra battles", color=discord.Color.red())
            if not items:
                embed.description = "No active battles were returned."
            for item in items[:12]:
                battle_id = getv(item, "id", default="unknown")
                embed.add_field(
                    name=f"Battle `{battle_id}`",
                    value=(
                        f"Attacker: `{getv(item, 'attacker_country_id', default='—')}`\n"
                        f"Defender: `{getv(item, 'defender_country_id', default='—')}`\n"
                        f"Region: `{getv(item, 'region_id', default='—')}` · Round: {getv(item, 'current_round', default='—')}"
                    ),
                    inline=False,
                )
            if len(items) > 12:
                embed.set_footer(text=f"Showing 12 of {len(items)} active battles")
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Battle lookup failed")
            await interaction.followup.send(f"Could not load battles: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="market", description="Show the current item price or a selection of market prices")
    @app_commands.describe(item_code="Optional item code, for example iron")
    async def market(interaction: discord.Interaction, item_code: str | None = None) -> None:
        await interaction.response.defer(thinking=True)
        try:
            prices = await api.market_prices()
            embed = discord.Embed(title="WarEra market prices", color=discord.Color.green())
            if item_code:
                match = prices.get(item_code)
                if match is None:
                    await interaction.followup.send(f"No price found for item code `{item_code}`.", ephemeral=True)
                    return
                embed.description = f"**{item_code}** · price `{number(getv(match, 'price'))}` · quantity `{number(getv(match, 'quantity'))}`"
                embed.set_footer(text=f"Last update: {getv(match, 'updated_at', default='not provided')}")
            else:
                rows = sorted(prices.items(), key=lambda pair: (getv(pair[1], "quantity", default=0) or 0), reverse=True)
                embed.description = "\n".join(
                    f"`{code}` — price **{number(getv(value, 'price'))}** · qty {number(getv(value, 'quantity'))}"
                    for code, value in rows[:20]
                ) or "No price data returned."
                embed.set_footer(text=f"Showing up to 20 of {len(prices)} items · quantity-sorted")
            await interaction.followup.send(embed=embed)
        except Exception as exc:
            log.exception("Market lookup failed")
            await interaction.followup.send(f"Could not load market prices: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="watch", description="Add a player to this server's automatic watchlist")
    @app_commands.describe(player_id="WarEra player ID")
    async def watch(interaction: discord.Interaction, player_id: str) -> None:
        guild_id = _require_guild(interaction)
        if guild_id is None:
            await interaction.response.send_message("Use this command inside a Discord server.", ephemeral=True)
            return
        player_id = player_id.strip()
        if db.count_watches(guild_id) >= settings.max_watches_per_guild:
            await interaction.response.send_message(
                f"This server reached its watch limit ({settings.max_watches_per_guild}).", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            profile = await api.player(player_id)
            username = str(getv(profile, "username", default=player_id))
            added = db.add_watch(guild_id, player_id, str(interaction.user.id))
            if not added:
                await interaction.followup.send(f"**{username}** is already on this server's watchlist.", ephemeral=True)
                return
            await interaction.followup.send(
                f"Added **{username}** (`{player_id}`) to the watchlist. The first poll records a baseline; later changes will be reported when an alert channel is configured.",
                ephemeral=True,
            )
        except Exception as exc:
            log.exception("Watch add failed for %s", player_id)
            await interaction.followup.send(f"Could not add this player: `{type(exc).__name__}`.", ephemeral=True)

    @bot.tree.command(name="unwatch", description="Remove a player from this server's watchlist")
    @app_commands.describe(player_id="WarEra player ID")
    async def unwatch(interaction: discord.Interaction, player_id: str) -> None:
        guild_id = _require_guild(interaction)
        if guild_id is None:
            await interaction.response.send_message("Use this command inside a Discord server.", ephemeral=True)
            return
        removed = db.remove_watch(guild_id, player_id.strip())
        await interaction.response.send_message(
            "Player removed from this server's watchlist." if removed else "That player was not on this server's watchlist.",
            ephemeral=True,
        )

    @bot.tree.command(name="watchlist", description="Show this server's watched players")
    async def watchlist(interaction: discord.Interaction) -> None:
        guild_id = _require_guild(interaction)
        if guild_id is None:
            await interaction.response.send_message("Use this command inside a Discord server.", ephemeral=True)
            return
        entries = db.list_watch_entries(guild_id)
        lines = [
            f"• **{row.get('username') or row['player_id']}** — `{row['player_id']}` · checked: {row.get('checked_at') or 'pending'}"
            for row in entries[:40]
        ]
        await interaction.response.send_message("\n".join(lines) or "Watchlist is empty.", ephemeral=True)

    @bot.tree.command(name="changes", description="Show recent changes for watched players")
    @app_commands.describe(player_id="Optional player ID", limit="Number of changes (1-20)")
    async def changes(
        interaction: discord.Interaction, player_id: str | None = None, limit: app_commands.Range[int, 1, 20] = 10
    ) -> None:
        guild_id = _require_guild(interaction)
        if guild_id is None:
            await interaction.response.send_message("Use this command inside a Discord server.", ephemeral=True)
            return
        rows = db.list_changes(guild_id=guild_id, player_id=player_id.strip() if player_id else None, limit=limit)
        if not rows:
            await interaction.response.send_message("No changes have been recorded yet.", ephemeral=True)
            return
        lines = []
        for row in rows:
            field_name = FIELD_LABELS.get(row.field, row.field.replace("_", " ").title())
            lines.append(
                f"**{row.username}** · {field_name}\n`{row.old_value}` → `{row.new_value}`\n<t:{int(datetime.fromisoformat(row.changed_at).timestamp())}:R>"
            )
        await interaction.response.send_message("\n\n".join(lines)[:1900], ephemeral=True)

    @bot.tree.command(name="alerts_channel", description="Set this channel as the player-change alert destination")
    @app_commands.default_permissions(manage_guild=True)
    async def alerts_channel(interaction: discord.Interaction) -> None:
        guild_id = _require_guild(interaction)
        if guild_id is None or interaction.channel_id is None:
            await interaction.response.send_message("Use this command inside a Discord server channel.", ephemeral=True)
            return
        member = interaction.user
        if not isinstance(member, discord.Member) or not member.guild_permissions.manage_guild:
            await interaction.response.send_message("You need the Manage Server permission to set the alert channel.", ephemeral=True)
            return
        db.set_alert_channel(guild_id, str(interaction.channel_id))
        await interaction.response.send_message(
            "This channel is now configured for automatic player-change alerts.", ephemeral=True
        )

    @bot.tree.command(name="system", description="Show assistant and API status")
    async def system(interaction: discord.Interaction) -> None:
        summary = db.summary()
        embed = discord.Embed(title="WarEra Assistant status", color=discord.Color.blurple())
        _add_field(embed, "Tracked entries", summary["watch_entries"])
        _add_field(embed, "Unique players", summary["unique_players"])
        _add_field(embed, "Recorded changes", summary["changes"])
        _add_field(embed, "Servers", summary["guilds"])
        _add_field(embed, "API quota remaining", api.rate_limit_remaining)
        _add_field(embed, "API quota limit", api.rate_limit_total)
        _add_field(embed, "Monitoring interval (seconds)", settings.watch_interval_seconds)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.event
    async def on_command_error(ctx: commands.Context[Any], error: commands.CommandError) -> None:
        log.error("Unexpected prefix-command error: %s", error)

    return bot
