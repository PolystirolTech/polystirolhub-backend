"""Install session-based quests with python -m scripts.install_minecraft_quests SERVER_ID."""

import argparse
import asyncio
from uuid import UUID, uuid5

from sqlalchemy.dialects.postgresql import insert

from app.db.session import AsyncSessionLocal
from app.models.game_server import GameServer
from app.models.quest import Quest, QuestType
from app.services.minecraft_quests import PREFIX


async def install(server_id):
	daily = QuestType.daily
	achievement = QuestType.achievement
	entries = [
		(daily, "join_today", "На связи", "Зайти на сервер сегодня", 1, 10),
		(daily, "playtime_daily", "Короткая сессия", "Сыграть 15 минут без учёта AFK", 900, 20),
		(daily, "playtime_daily", "Вечер на сервере", "Сыграть 30 минут без учёта AFK", 1800, 30),
		(achievement, "first_visit", "Первый визит", "Зайти на сервер с привязанным аккаунтом", 1, 25),
		(achievement, "season_playtime", "Освоился", "Сыграть 2 часа без учёта AFK", 7200, 100),
		(achievement, "active_days", "Завсегдатай", "Сыграть по 15 минут в 5 разных дней", 5, 0),
		(achievement, "season_playtime", "Участник сезона", "Сыграть 10 часов за сезон", 36000, 0),
		(achievement, "season_playtime", "Ветеран сезона", "Сыграть 50 часов за сезон", 180000, 0),
	]
	async with AsyncSessionLocal() as db:
		server = await db.get(GameServer, server_id)
		if not server or not server.season_start or not server.season_end:
			raise SystemExit("Укажите ID сервера с датами сезона.")
		for kind, metric, name, description, target, xp in entries:
			key = f"{PREFIX}{server_id}:{metric}"
			await db.execute(insert(Quest).values(
				id=uuid5(server_id, f"{kind.value}:{metric}:{target}"),
				name=name, description=f"{description} на сервере {server.name}",
				quest_type=kind, condition_key=key, target_value=target,
				reward_xp=xp, reward_balance=0, is_active=True,
			).on_conflict_do_nothing(index_elements=[Quest.id]))
		await db.commit()


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("server_id", type=UUID)
	asyncio.run(install(parser.parse_args().server_id))
