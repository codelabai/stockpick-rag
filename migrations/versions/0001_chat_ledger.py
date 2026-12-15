"""대화 원장: 대화 세션(conversations) + 질문·답변 턴(turns)

Day020 의 conversations/messages 구조를 금융권 감사 요건에 맞게 넓혔다.
- 턴은 지우지 않는다(append-only). 사용자의 '대화 지우기'는 세션을 닫을 뿐(end_reason='cleared') 감사 기록은 남는다.
- 사용자마다 열린 세션은 하나 — 부분 유니크 인덱스로 동시 요청에도 세션이 둘로 갈라지지 않게 한다.
- 질문·답변은 저장 전에 개인정보를 마스킹한다(Day029) — pii_masked 는 가린 건수.
- turn_key(UUID)는 멱등 키 — 연결이 끊겨 같은 턴을 다시 보내도 한 번만 들어간다.
- record_turn() 저장 함수: 세션 만료 판단·새 세션 열기·턴 기록·최근 활동 갱신을 DB 안에서 한 번에(왕복 1회, 원자적).
  Neon 까지 왕복이 약 0.2초라 문장마다 따로 보내면 답변마다 1초 넘게 늦어진다(2026-12-15 실측).

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None

TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    op.create_table(
        "conversations",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("started_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("ended_at", TS),
        sa.Column("end_reason", sa.String(16)),  # cleared(사용자) / timeout(무활동)
        schema=schema)
    op.create_index("ux_conversations_open", "conversations", ["user_id"], unique=True, schema=schema,
                    postgresql_where=sa.text("ended_at IS NULL"))
    op.create_table(
        "turns",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("turn_key", postgresql.UUID(as_uuid=False), nullable=False, unique=True),
        sa.Column("conversation_id", sa.BigInteger, sa.ForeignKey(f"{schema}.conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("rewritten", sa.Text),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("refused", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("refusal_type", sa.String(32)),
        sa.Column("model", sa.String(80)),
        sa.Column("cited", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("issues", sa.Integer, nullable=False, server_default="0"),
        sa.Column("pii_masked", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        schema=schema)
    op.create_index("ix_turns_user_created", "turns", ["user_id", "created_at"], schema=schema)
    op.create_index("ix_turns_conversation", "turns", ["conversation_id", "id"], schema=schema)
    op.execute(RECORD_TURN.replace("{s}", f'"{schema}"'))


def downgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    op.execute(f'DROP FUNCTION IF EXISTS "{schema}".record_turn')
    op.drop_table("turns", schema=schema)
    op.drop_index("ux_conversations_open", "conversations", schema=schema)
    op.drop_table("conversations", schema=schema)


# 스키마 이름은 env.py 에서 소문자·숫자·밑줄만 허용하도록 검증된 뒤 {s} 자리에 들어간다
RECORD_TURN = """
CREATE OR REPLACE FUNCTION {s}.record_turn(
    p_key uuid, p_user text, p_role text, p_ttl float8, p_question text, p_rewritten text, p_answer text,
    p_refused boolean, p_refusal_type text, p_model text, p_cited jsonb, p_issues int, p_pii int)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
    cid bigint;
    expired boolean;
BEGIN
    SELECT id, (p_ttl > 0 AND last_at < clock_timestamp() - make_interval(secs => p_ttl)) INTO cid, expired
      FROM {s}.conversations WHERE user_id = p_user AND ended_at IS NULL FOR UPDATE;
    IF cid IS NOT NULL AND expired THEN  -- 무활동 TTL 을 넘긴 세션은 마지막 활동 시각으로 닫는다
        UPDATE {s}.conversations SET ended_at = last_at, end_reason = 'timeout' WHERE id = cid;
        cid := NULL;
    END IF;
    IF cid IS NULL THEN  -- 동시 요청이 먼저 열었으면 그 세션을 쓴다(ux_conversations_open)
        INSERT INTO {s}.conversations (user_id, role) VALUES (p_user, p_role)
        ON CONFLICT (user_id) WHERE ended_at IS NULL DO UPDATE SET last_at = clock_timestamp()
        RETURNING id INTO cid;
    END IF;
    INSERT INTO {s}.turns (turn_key, conversation_id, user_id, role, question, rewritten, answer, refused,
                           refusal_type, model, cited, issues, pii_masked)
    VALUES (p_key, cid, p_user, p_role, p_question, p_rewritten, p_answer, p_refused,
            p_refusal_type, p_model, p_cited, p_issues, p_pii)
    ON CONFLICT (turn_key) DO NOTHING;
    UPDATE {s}.conversations SET last_at = clock_timestamp() WHERE id = cid;
    RETURN cid;
END $$;
"""
