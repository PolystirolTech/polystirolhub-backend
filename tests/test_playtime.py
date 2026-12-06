from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.api.v1.endpoints.statistics import get_player_sessions
from app.services import quest_progress


@pytest.mark.parametrize(
    ("start", "end", "afk", "expected"),
    [
        (1000, 3000, 0, 2000),
        (1000, 3000, 2000, 0),
        (0, 2000, 0, 1000),
        (0, 2000, 1000, 500),
        (3000, 5000, 0, 1000),
        (3000, 1000, 0, 0),
    ],
)
def test_daily_active_ms(start, end, afk, expected):
    assert quest_progress.daily_active_ms(start, end, afk, 1000, 4000) == expected


async def test_daily_playtime_sums_saved_sessions_from_both_games(monkeypatch):
    start = int(datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc).timestamp() * 1000)
    db = AsyncMock()
    db.execute.side_effect = [
        Mock(all=lambda: [("MC", "mc"), ("STEAM", "steam")]),
        [(start - 60_000, start + 60_000, 20_000), (start + 90_000, start + 150_000, 0)],
        [(start + 180_000, start + 210_000)],
    ]
    update = AsyncMock()
    monkeypatch.setattr(quest_progress, "update_progress", update)
    user_id = uuid4()

    await quest_progress.refresh_daily_playtime(user_id, db)

    update.assert_awaited_once_with(
        "playtime_daily", user_id, 0, db, absolute_value=140,
        quest_type_filter=quest_progress.QuestType.daily,
    )


async def test_minecraft_session_history_distinguishes_open_and_full_afk():
    start = 1_800_000_000_000
    common = dict(server_id=1, session_start=start, mob_kills=0, deaths=0)
    rows = [
        SimpleNamespace(id=1, session_end=None, afk_time=None, **common),
        SimpleNamespace(id=2, session_end=start + 60_000, afk_time=60_000, **common),
    ]
    db = AsyncMock()
    db.execute.side_effect = [
        Mock(scalar_one_or_none=lambda: SimpleNamespace(id=1)),
        Mock(scalars=lambda: Mock(all=lambda: rows)),
    ]

    opened, afk = await get_player_sessions(str(uuid4()), server_id=None, db=db)

    assert opened.session_date_end is None
    assert opened.playtime is None
    assert afk.session_date_end is not None
    assert afk.playtime == 0
