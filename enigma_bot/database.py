from __future__ import annotations

import os
import time
from typing import Optional

import aiosqlite

DB_PATH = os.getenv("DB_PATH", "enigmas.db")


class Database:
    def __init__(self, path: str = DB_PATH):
        self.path = path

    async def initialize(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA foreign_keys = ON")

            await db.execute("""
                CREATE TABLE IF NOT EXISTS players (
                    user_id         INTEGER NOT NULL,
                    guild_id        INTEGER NOT NULL,
                    score           INTEGER NOT NULL DEFAULT 0,
                    total_solved    INTEGER NOT NULL DEFAULT 0,
                    total_time_secs INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS seasons (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id   INTEGER NOT NULL,
                    name       TEXT    NOT NULL,
                    created_at REAL    NOT NULL,
                    UNIQUE (guild_id, name)
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS season_scores (
                    season_id INTEGER NOT NULL,
                    user_id   INTEGER NOT NULL,
                    score     INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (season_id, user_id),
                    FOREIGN KEY (season_id) REFERENCES seasons(id) ON DELETE CASCADE
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id        INTEGER PRIMARY KEY,
                    active_season_id INTEGER,
                    log_channel_id  INTEGER
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS enigmas (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id         INTEGER NOT NULL,
                    channel_id       INTEGER NOT NULL,
                    title            TEXT    NOT NULL,
                    question         TEXT    NOT NULL,
                    answer           TEXT    NOT NULL,
                    image_url        TEXT,
                    hint             TEXT,
                    points           INTEGER NOT NULL DEFAULT 1,
                    max_attempts     INTEGER NOT NULL DEFAULT 0,
                    cooldown_minutes INTEGER NOT NULL DEFAULT 0,
                    created_at       REAL    NOT NULL,
                    status           TEXT    NOT NULL DEFAULT 'active',
                    solved_by        INTEGER,
                    solved_at        REAL,
                    time_to_solve    REAL
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS achievements (
                    user_id    INTEGER NOT NULL,
                    guild_id   INTEGER NOT NULL,
                    key        TEXT    NOT NULL,
                    awarded_at REAL    NOT NULL,
                    PRIMARY KEY (user_id, guild_id, key)
                )
            """)

            # Migrações silenciosas para DBs existentes
            migrations = [
                ("enigmas",       "points",           "INTEGER NOT NULL DEFAULT 1"),
                ("enigmas",       "max_attempts",     "INTEGER NOT NULL DEFAULT 0"),
                ("enigmas",       "cooldown_minutes",  "INTEGER NOT NULL DEFAULT 0"),
                ("guild_settings","log_channel_id",   "INTEGER"),
            ]
            for table, column, definition in migrations:
                try:
                    await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                except Exception:
                    pass

            # Migra answer_channel_id → log_channel_id se vier de versão anterior
            try:
                await db.execute("""
                    UPDATE guild_settings
                    SET log_channel_id = answer_channel_id
                    WHERE log_channel_id IS NULL AND answer_channel_id IS NOT NULL
                """)
            except Exception:
                pass

            await db.commit()

    # ── Players ───────────────────────────────────────────────────────────────

    async def get_or_create_player(self, user_id: int, guild_id: int) -> dict:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM players WHERE user_id=? AND guild_id=?", (user_id, guild_id)
            )
            row = await cur.fetchone()
            if not row:
                await db.execute(
                    "INSERT INTO players (user_id, guild_id) VALUES (?,?)", (user_id, guild_id)
                )
                await db.commit()
                cur = await db.execute(
                    "SELECT * FROM players WHERE user_id=? AND guild_id=?", (user_id, guild_id)
                )
                row = await cur.fetchone()
            return dict(row)

    async def get_player_stats(self, user_id: int, guild_id: int) -> dict:
        return await self.get_or_create_player(user_id, guild_id)

    async def get_ranking(self, guild_id: int, limit: int = 10) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """
                SELECT user_id, score, total_solved
                FROM   players
                WHERE  guild_id=?
                ORDER  BY score DESC, total_time_secs ASC
                LIMIT  ?
                """,
                (guild_id, limit),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def record_solve(
        self, user_id: int, guild_id: int, time_to_solve: float, points: int
    ) -> dict:
        active = await self.get_active_season(guild_id)

        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row

            await db.execute(
                """
                INSERT INTO players (user_id, guild_id, score, total_solved, total_time_secs)
                VALUES (?,?, ?, 1, ?)
                ON CONFLICT(user_id, guild_id) DO UPDATE SET
                    score           = score + ?,
                    total_solved    = total_solved + 1,
                    total_time_secs = total_time_secs + ?
                """,
                (user_id, guild_id, points, int(time_to_solve), points, int(time_to_solve)),
            )

            if active:
                await db.execute(
                    """
                    INSERT INTO season_scores (season_id, user_id, score)
                    VALUES (?,?, ?)
                    ON CONFLICT(season_id, user_id) DO UPDATE SET score = score + ?
                    """,
                    (active["id"], user_id, points, points),
                )

            await db.commit()

            cur = await db.execute(
                "SELECT * FROM players WHERE user_id=? AND guild_id=?", (user_id, guild_id)
            )
            return dict(await cur.fetchone())

    # Protege contra score negativo com MAX(0, score + amount)
    async def adjust_points(self, user_id: int, guild_id: int, amount: int) -> dict:
        active = await self.get_active_season(guild_id)

        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row

            await db.execute(
                "UPDATE players SET score = MAX(0, score + ?) WHERE user_id=? AND guild_id=?",
                (amount, user_id, guild_id),
            )

            if active:
                cur = await db.execute(
                    "SELECT score FROM season_scores WHERE season_id=? AND user_id=?",
                    (active["id"], user_id),
                )
                row = await cur.fetchone()
                if row:
                    await db.execute(
                        "UPDATE season_scores SET score = MAX(0, score + ?) WHERE season_id=? AND user_id=?",
                        (amount, active["id"], user_id),
                    )
                else:
                    await db.execute(
                        "INSERT INTO season_scores (season_id, user_id, score) VALUES (?,?,?)",
                        (active["id"], user_id, max(0, amount)),
                    )

            await db.commit()

            cur = await db.execute(
                "SELECT * FROM players WHERE user_id=? AND guild_id=?", (user_id, guild_id)
            )
            return dict(await cur.fetchone())

    # ── Enigmas ───────────────────────────────────────────────────────────────

    async def add_enigma(
        self,
        guild_id: int,
        channel_id: int,
        title: str,
        question: str,
        answer: str,
        image_url: Optional[str],
        points: int,
        max_attempts: int,
        cooldown_minutes: int,
        created_at: float,
    ) -> int:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                """
                INSERT INTO enigmas
                    (guild_id, channel_id, title, question, answer, image_url,
                     points, max_attempts, cooldown_minutes, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (guild_id, channel_id, title, question, answer, image_url,
                 points, max_attempts, cooldown_minutes, created_at),
            )
            await db.commit()
            return cur.lastrowid

    async def save_hint(self, enigma_id: int, hint: str) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("UPDATE enigmas SET hint=? WHERE id=?", (hint, enigma_id))
            await db.commit()

    async def mark_solved(
        self, enigma_id: int, user_id: int, solved_at: float, time_to_solve: float
    ) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                UPDATE enigmas
                SET status='solved', solved_by=?, solved_at=?, time_to_solve=?
                WHERE id=?
                """,
                (user_id, solved_at, time_to_solve, enigma_id),
            )
            await db.commit()

    async def mark_ended(self, enigma_id: int, status: str = "cancelled") -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("UPDATE enigmas SET status=? WHERE id=?", (status, enigma_id))
            await db.commit()

    # Retorna todos os enigmas com status='active' para recuperação no on_ready
    async def get_active_enigmas(self) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """
                SELECT id, guild_id, channel_id, title, answer, image_url,
                       points, max_attempts, cooldown_minutes, created_at
                FROM   enigmas
                WHERE  status = 'active'
                """
            )
            return [dict(r) for r in await cur.fetchall()]

    # ── Configurações do servidor ─────────────────────────────────────────────

    async def get_log_channel(self, guild_id: int) -> Optional[int]:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                "SELECT log_channel_id FROM guild_settings WHERE guild_id=?", (guild_id,)
            )
            row = await cur.fetchone()
            return row[0] if row and row[0] else None

    async def set_log_channel(self, guild_id: int, channel_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO guild_settings (guild_id, log_channel_id) VALUES (?,?)
                ON CONFLICT(guild_id) DO UPDATE SET log_channel_id=?
                """,
                (guild_id, channel_id, channel_id),
            )
            await db.commit()

    # ── Temporadas ────────────────────────────────────────────────────────────

    async def create_season(self, guild_id: int, name: str, created_at: float) -> Optional[int]:
        try:
            async with aiosqlite.connect(self.path) as db:
                cur = await db.execute(
                    "INSERT INTO seasons (guild_id, name, created_at) VALUES (?,?,?)",
                    (guild_id, name, created_at),
                )
                await db.commit()
                return cur.lastrowid
        except aiosqlite.IntegrityError:
            return None

    async def delete_season(self, guild_id: int, name: str) -> bool:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            cur = await db.execute(
                "SELECT id FROM seasons WHERE guild_id=? AND name=?", (guild_id, name)
            )
            row = await cur.fetchone()
            if not row:
                return False

            season_id = row[0]
            await db.execute(
                "UPDATE guild_settings SET active_season_id=NULL WHERE guild_id=? AND active_season_id=?",
                (guild_id, season_id),
            )
            await db.execute("DELETE FROM seasons WHERE id=?", (season_id,))
            await db.commit()
            return True

    async def get_seasons(self, guild_id: int) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT id, name, created_at FROM seasons WHERE guild_id=? ORDER BY created_at DESC",
                (guild_id,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def get_season_by_name(self, guild_id: int, name: str) -> Optional[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT id, name, created_at FROM seasons WHERE guild_id=? AND name=?",
                (guild_id, name),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_active_season(self, guild_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """
                SELECT s.id, s.name, s.created_at
                FROM   seasons s
                JOIN   guild_settings gs ON gs.active_season_id = s.id
                WHERE  gs.guild_id = ?
                """,
                (guild_id,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def set_active_season(self, guild_id: int, season_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO guild_settings (guild_id, active_season_id) VALUES (?,?)
                ON CONFLICT(guild_id) DO UPDATE SET active_season_id=?
                """,
                (guild_id, season_id, season_id),
            )
            await db.commit()

    async def get_season_ranking(self, season_id: int, limit: int = 10) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT user_id, score FROM season_scores WHERE season_id=? ORDER BY score DESC LIMIT ?",
                (season_id, limit),
            )
            return [dict(r) for r in await cur.fetchall()]

    # ── Conquistas ────────────────────────────────────────────────────────────

    async def award_achievement(self, user_id: int, guild_id: int, key: str) -> bool:
        try:
            async with aiosqlite.connect(self.path) as db:
                await db.execute(
                    "INSERT INTO achievements (user_id, guild_id, key, awarded_at) VALUES (?,?,?,?)",
                    (user_id, guild_id, key, time.time()),
                )
                await db.commit()
                return True
        except aiosqlite.IntegrityError:
            return False

    async def remove_achievement(self, user_id: int, guild_id: int, key: str) -> bool:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                "DELETE FROM achievements WHERE user_id=? AND guild_id=? AND key=?",
                (user_id, guild_id, key),
            )
            await db.commit()
            return cur.rowcount > 0

    async def get_achievements(self, user_id: int, guild_id: int) -> list[str]:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                "SELECT key FROM achievements WHERE user_id=? AND guild_id=? ORDER BY awarded_at ASC",
                (user_id, guild_id),
            )
            return [r[0] for r in await cur.fetchall()]
