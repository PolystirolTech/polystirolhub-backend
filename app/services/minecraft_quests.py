"""Quest conditions derived from recorded Minecraft sessions."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import select

from app.models.game_server import GameServer
from app.models.quest import Quest, QuestType
from app.models.statistics import MinecraftServer, MinecraftSession, MinecraftUser
from app.models.user import ExternalLink

PREFIX = "minecraft_session:"
DAY_MS = 86_400_000


def midnight(day):
	return int(datetime.combine(day, time.min, timezone.utc).timestamp() * 1000)


async def refresh_minecraft_quests(user_id, db):
	from app.services.quest_progress import daily_active_ms, update_progress

	keys = (await db.execute(select(Quest.condition_key, Quest.quest_type).where(
		Quest.is_active, Quest.condition_key.startswith(PREFIX)
	).distinct())).all()
	if not keys:
		return

	player = await db.scalar(select(ExternalLink.external_id).where(
		ExternalLink.user_id == user_id, ExternalLink.platform == "MC"
	).limit(1))
	if not player:
		return

	today = midnight(date.today())
	grouped = defaultdict(list)
	for key, quest_type in keys:
		try:
			server_id, metric = key[len(PREFIX):].split(":", 1)
			grouped[UUID(server_id)].append((key, quest_type, metric))
		except ValueError:
			continue

	for server_id, conditions in grouped.items():
		server = await db.get(GameServer, server_id)
		if not server or not server.season_start or not server.season_end:
			continue
		start = midnight(server.season_start)
		end = min(midnight(server.season_end + timedelta(days=1)),
				  int(datetime.now(timezone.utc).timestamp() * 1000))
		if end <= start:
			continue
		rows = (await db.execute(
			select(MinecraftSession.session_start, MinecraftSession.session_end,
				   MinecraftSession.afk_time)
			.join(MinecraftUser, MinecraftUser.id == MinecraftSession.user_id)
			.join(MinecraftServer, MinecraftServer.id == MinecraftSession.server_id)
			.where(MinecraftUser.uuid == player, MinecraftServer.game_server_id == server_id,
				   MinecraftSession.session_start < end, MinecraftSession.session_end > start)
		)).all()
		days = defaultdict(int)
		total = 0
		for joined, left, afk in rows:
			total += daily_active_ms(joined, left, afk or 0, start, end)
			first_day = max(start, joined // DAY_MS * DAY_MS)
			for day in range(first_day, min(left, end), DAY_MS):
				days[day] += daily_active_ms(joined, left, afk or 0, day, min(day + DAY_MS, end))
		values = {
			"join_today": int(any(max(start, today) <= joined < min(end, today + DAY_MS)
								  for joined, _, _ in rows)),
			"playtime_daily": days[today] // 1000,
			"first_visit": int(bool(rows)),
			"season_playtime": total // 1000,
			"active_days": sum(duration >= 900_000 for duration in days.values()),
		}
		for key, kind, metric in conditions:
			if metric in values and (kind != QuestType.daily or start <= today < end):
				await update_progress(key, user_id, 0, db, absolute_value=values[metric],
									  quest_type_filter=kind)
