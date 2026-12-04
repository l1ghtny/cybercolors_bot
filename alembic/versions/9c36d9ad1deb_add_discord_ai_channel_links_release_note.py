"""Add product release note 2026-12-04-discord-ai-channel-links.

Revision ID: 9c36d9ad1deb
Revises: eb3ca5db69a9
Create Date: 2026-12-04T11:15:40.489352+00:00
"""

from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = '9c36d9ad1deb'
down_revision = 'eb3ca5db69a9'
branch_labels = None
depends_on = None


NOTE_ID = '2026-12-04-discord-ai-channel-links'


def _release_notes_table() -> sa.TableClause:
    return sa.table(
        "product_release_notes",
        sa.column("id", sa.String),
        sa.column("published_at", sa.TIMESTAMP(timezone=True)),
        sa.column("title_en", sa.String),
        sa.column("title_ru", sa.String),
        sa.column("summary_en", sa.Text),
        sa.column("summary_ru", sa.Text),
        sa.column("change_type", sa.String),
        sa.column("surface", sa.String),
        sa.column("feature_en", sa.String),
        sa.column("feature_ru", sa.String),
        sa.column("action_label_en", sa.String),
        sa.column("action_label_ru", sa.String),
        sa.column("action_path", sa.String),
        sa.column("changes", sa.JSON),
        sa.column("is_published", sa.Boolean),
        sa.column("is_public", sa.Boolean),
        sa.column("public_slug", sa.String),
        sa.column("public_title_en", sa.String),
        sa.column("public_title_ru", sa.String),
        sa.column("public_summary_en", sa.Text),
        sa.column("public_summary_ru", sa.Text),
        sa.column("public_action_label_en", sa.String),
        sa.column("public_action_label_ru", sa.String),
        sa.column("public_action_url", sa.String),
        sa.column("public_image_url", sa.String),
    )


def upgrade() -> None:
    table = _release_notes_table()
    op.get_bind().execute(
        table.insert().values(
            id=NOTE_ID,
            published_at=datetime(
                2026, 12, 4,
                11, 15, 40,
                tzinfo=timezone.utc,
            ),
            title_en='Clickable channel links in AI replies',
            title_ru='Ссылки на каналы в ответах ИИ',
            summary_en='When the bot refers to a Discord channel, you can open it by clicking its name in the reply.',
            summary_ru='Если бот упоминает канал Discord, его можно открыть прямо из ответа, нажав на название.',
            change_type='fixed',
            surface='bot',
            feature_en='Discord · AI replies',
            feature_ru='Discord · Ответы ИИ',
            action_label_en=None,
            action_label_ru=None,
            action_path=None,
            changes=sa.cast(
                op.inline_literal('[{"en": "Fixed channel mentions that appeared as numeric IDs inside code formatting.", "ru": "Исправили отображение упоминаний каналов, которые раньше выглядели как набор цифр."}]', type_=sa.Text()),
                sa.JSON(),
            ),
            is_published=True,
            is_public=False,
            public_slug=None,
            public_title_en=None,
            public_title_ru=None,
            public_summary_en=None,
            public_summary_ru=None,
            public_action_label_en=None,
            public_action_label_ru=None,
            public_action_url=None,
            public_image_url=None,
        )
    )


def downgrade() -> None:
    table = _release_notes_table()
    op.get_bind().execute(table.delete().where(table.c.id == NOTE_ID))
