import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from src.modules.ai.models import AIMessage
from src.modules.chat_bot.create_response import AIAnswerTimeoutError, _answer_timeout_seconds, _create_ai_response
from src.modules.localization.service import tr


class FakeSessionContext:
    def __init__(self, session="session"):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeGuild:
    id = 123
    owner_id = 999


class FakeAuthor:
    id = 456
    roles = []

    class Permissions:
        @staticmethod
        def to_dict():
            return {"manage_guild": True, "administrator": False}

    guild_permissions = Permissions()


class FakeChannel:
    id = 789

    class Permissions:
        view_channel = True

    @staticmethod
    def permissions_for(_author):
        return FakeChannel.Permissions()


class FakeMessage:
    guild = FakeGuild()
    author = FakeAuthor()
    channel = FakeChannel()
    id = 111
    content = "hello"
    attachments = []


class FakeImageAttachment:
    filename = "image.png"
    content_type = "image/png"
    size = 1024
    url = "https://cdn.discordapp.com/attachments/1/image.png"


def test_ai_answer_timeout_defaults_to_one_minute(monkeypatch):
    monkeypatch.delenv("AI_ANSWER_TIMEOUT_SECONDS", raising=False)
    assert _answer_timeout_seconds() == 60


def test_create_ai_response_times_out(monkeypatch):
    import src.modules.chat_bot.create_response as create_response

    class SlowAI:
        async def answer(self, *_args, **_kwargs):
            await asyncio.sleep(0.05)

    monkeypatch.setenv("AI_ANSWER_TIMEOUT_SECONDS", "0.001")
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext())
    monkeypatch.setattr(create_response, "ai_main_class", SlowAI())

    with pytest.raises(AIAnswerTimeoutError):
        asyncio.run(
            _create_ai_response(
                content="hello",
                message=FakeMessage(),
                conversation=[AIMessage(role="user", content="previous")],
            )
        )


def test_create_ai_response_logs_success(monkeypatch):
    import src.modules.chat_bot.create_response as create_response
    from src.modules.ai.models import AIResponse

    class FakeLogSession:
        def __init__(self):
            self.added = None
            self.committed = False

        def add(self, item):
            self.added = item

        async def flush(self):
            return None

        async def commit(self):
            self.committed = True

        async def rollback(self):
            return None

    class SuccessfulAI:
        async def answer(self, *_args, **_kwargs):
            return AIResponse(
                content="hello back",
                model="test-model",
                provider="fake",
                total_tokens=9,
                tool_call_count=1,
                id="resp-1",
            )

    session = FakeLogSession()
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext(session))
    monkeypatch.setattr(create_response, "ai_main_class", SuccessfulAI())

    content, tokens = asyncio.run(
        _create_ai_response(
            content="hello",
            message=FakeMessage(),
            conversation=[AIMessage(role="user", content="previous")],
        )
    )

    assert content == "hello back"
    assert tokens == 9
    assert session.committed is True
    assert session.added is not None
    assert session.added.status == "success"
    assert session.added.message_id == 111
    assert session.added.total_tokens == 9
    assert session.added.tool_call_count == 1


def test_create_ai_response_passes_server_tool_settings(monkeypatch):
    import src.modules.chat_bot.create_response as create_response
    from src.db.models import ServerAISettings
    from src.modules.ai.models import AIResponse

    class FakeSettingsSession:
        async def get(self, model, server_id):
            assert model is ServerAISettings
            assert server_id == 123
            return ServerAISettings(server_id=server_id, answer_enabled_tools=["get_server_activity"])

        def add(self, item):
            return None

        async def flush(self):
            return None

        async def commit(self):
            return None

        async def rollback(self):
            return None

    class CapturingAI:
        def __init__(self):
            self.enabled_tool_names = None
            self.command_guidance_mode = None
            self.assistant_input = None

        async def answer(self, assistant_input, *_args, **kwargs):
            self.enabled_tool_names = kwargs["enabled_tool_names"]
            self.command_guidance_mode = kwargs["command_guidance_mode"]
            self.assistant_input = assistant_input
            return AIResponse(content="done", model="test-model", provider="fake")

    ai = CapturingAI()
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext(FakeSettingsSession()))
    monkeypatch.setattr(create_response, "ai_main_class", ai)

    asyncio.run(
        _create_ai_response(
            content="hello",
            message=FakeMessage(),
            conversation=[],
        )
    )

    assert ai.enabled_tool_names == {"get_server_activity"}
    assert ai.command_guidance_mode == "personalized"
    assert ai.assistant_input.author_permission_names == ["manage_guild"]
    assert ai.assistant_input.author_visible_channel_ids == [789]
    assert ai.assistant_input.author_is_owner is False
    assert ai.assistant_input.author_is_administrator is False


def test_create_ai_response_passes_only_discord_visible_channels(monkeypatch):
    import src.modules.chat_bot.create_response as create_response
    from src.db.models import ServerAISettings
    from src.modules.ai.models import AIResponse

    class ScopedChannel:
        def __init__(self, channel_id, visible):
            self.id = channel_id
            self.visible = visible

        def permissions_for(self, _author):
            return type("Permissions", (), {"view_channel": self.visible})()

    class ScopedGuild(FakeGuild):
        channels = [ScopedChannel(100, True), ScopedChannel(200, False)]
        threads = [ScopedChannel(300, True)]

    class ScopedMessage(FakeMessage):
        guild = ScopedGuild()
        channel = ScopedGuild.channels[0]

    class FakeSettingsSession:
        async def get(self, model, server_id):
            assert model is ServerAISettings
            return ServerAISettings(server_id=server_id, answer_enabled_tools=["get_server_activity"])

        def add(self, _item):
            return None

        async def flush(self):
            return None

        async def commit(self):
            return None

    class CapturingAI:
        assistant_input = None

        async def answer(self, assistant_input, *_args, **_kwargs):
            self.assistant_input = assistant_input
            return AIResponse(content="done", model="test-model", provider="fake")

    ai = CapturingAI()
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext(FakeSettingsSession()))
    monkeypatch.setattr(create_response, "ai_main_class", ai)

    asyncio.run(_create_ai_response(content="hello", message=ScopedMessage(), conversation=[]))

    assert ai.assistant_input.author_visible_channel_ids == [100, 300]


def test_create_ai_response_passes_current_message_images(monkeypatch):
    import src.modules.chat_bot.create_response as create_response
    from src.modules.ai.models import AIResponse

    class ImageMessage(FakeMessage):
        attachments = [FakeImageAttachment()]

    class CapturingAI:
        def __init__(self):
            self.assistant_input = None

        async def answer(self, assistant_input, *_args, **_kwargs):
            self.assistant_input = assistant_input
            return AIResponse(content="seen", model="test-model", provider="fake")

    ai = CapturingAI()
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext())
    monkeypatch.setattr(create_response, "ai_main_class", ai)

    asyncio.run(
        _create_ai_response(
            content="what is this?",
            message=ImageMessage(),
            conversation=[],
        )
    )

    assert ai.assistant_input is not None
    assert len(ai.assistant_input.images) == 1
    assert ai.assistant_input.images[0].url == FakeImageAttachment.url
    assert ai.assistant_input.images[0].detail == "high"


def test_create_response_to_dialog_preserves_conversation_and_current_images(monkeypatch):
    import src.modules.chat_bot.create_response as create_response
    from src.modules.ai.models import AIImageInput, AIResponse

    previous_image = AIImageInput(
        url="https://cdn.discordapp.com/attachments/1/previous.png",
        source="attachment",
        label="previous.png",
        content_type="image/png",
    )
    current_image = AIImageInput(
        url="https://cdn.discordapp.com/attachments/1/current.png",
        source="attachment",
        label="current.png",
        content_type="image/png",
    )

    class CapturingAI:
        def __init__(self):
            self.assistant_input = None

        async def answer(self, assistant_input, *_args, **_kwargs):
            self.assistant_input = assistant_input
            return AIResponse(content="seen", model="test-model", provider="fake")

    ai = CapturingAI()
    monkeypatch.setattr(create_response, "get_async_session", lambda: FakeSessionContext())
    monkeypatch.setattr(create_response, "ai_main_class", ai)

    asyncio.run(
        create_response.create_response_to_dialog(
            [
                {"role": "user", "content": "", "images": [previous_image]},
                {"role": "assistant", "content": "What should I inspect?"},
                {"role": "user", "content": "this one", "images": [current_image]},
            ],
            message=FakeMessage(),
            reply_context={
                "message_id": 222,
                "author": 777,
                "author_display_name": "Original Poster",
                "author_is_bot": False,
            },
        )
    )

    assert ai.assistant_input is not None
    assert ai.assistant_input.images == [current_image]
    assert ai.assistant_input.conversation[0].images == [previous_image]
    assert ai.assistant_input.reply_to_message_id == 222
    assert ai.assistant_input.reply_to_author_user_id == 777
    assert ai.assistant_input.reply_to_author_display_name == "Original Poster"
    assert ai.assistant_input.reply_to_author_is_bot is False


def test_decide_on_response_localizes_reply_thread_limit(monkeypatch):
    import src.modules.chat_bot.message_processing as message_processing

    class FakeClient:
        user = type("BotUser", (), {"id": 999})()

    async def fake_count_replies(_message):
        return message_processing.REPLY_THREAD_LIMIT + 1, []

    monkeypatch.setattr(message_processing, "check_replies", lambda _message: True)
    monkeypatch.setattr(message_processing, "count_replies", fake_count_replies)

    content, tokens = asyncio.run(
        message_processing.decide_on_response(FakeMessage(), FakeClient(), locale="en")
    )

    assert "up to 20 messages" in content
    assert tokens == 0


def test_verify_user_allows_referenced_message_from_another_user():
    import src.modules.chat_bot.message_processing as message_processing

    class FakeClient:
        user = type("BotUser", (), {"id": 999})()

    assert message_processing.verify_user(
        [{"author": 111, "content": "look at this image"}],
        FakeMessage(),
        FakeClient(),
    )


def test_verify_user_blocks_different_user_continuing_existing_bot_thread():
    import src.modules.chat_bot.message_processing as message_processing

    class FakeClient:
        user = type("BotUser", (), {"id": 999})()

    assert not message_processing.verify_user(
        [
            {"author": 999, "content": "previous answer"},
            {"author": 111, "content": "<@999> previous question"},
            {"author": 222, "content": "referenced context"},
        ],
        FakeMessage(),
        FakeClient(),
    )


def test_decide_on_response_allows_other_user_reference(monkeypatch):
    import src.modules.chat_bot.message_processing as message_processing

    class FakeClient:
        user = type("BotUser", (), {"id": 999})()

    async def fake_count_replies(_message):
        return 1, [
            {
                "message_id": 222,
                "author": 111,
                "author_display_name": "Original Poster",
                "author_is_bot": False,
                "content": "hello",
            }
        ]

    async def fake_create_response_to_dialog(messages, **kwargs):
        assert len(messages) == 2
        assert [item["role"] for item in messages] == ["user", "user"]
        assert messages[0]["content"] == "[Discord message author: Original Poster (user_id: 111)]\nhello"
        assert kwargs["reply_context"] == {
            "message_id": 222,
            "author": 111,
            "author_display_name": "Original Poster",
            "author_is_bot": False,
            "content": "hello",
        }
        return "answer", 12

    monkeypatch.setattr(message_processing, "check_replies", lambda _message: True)
    monkeypatch.setattr(message_processing, "count_replies", fake_count_replies)
    monkeypatch.setattr(message_processing, "create_response_to_dialog", fake_create_response_to_dialog)

    content, tokens = asyncio.run(
        message_processing.decide_on_response(FakeMessage(), FakeClient(), locale="en")
    )

    assert content == "answer"
    assert tokens == 12


def test_decide_on_response_localizes_multi_user_reply_thread(monkeypatch):
    import src.modules.chat_bot.message_processing as message_processing

    class FakeClient:
        user = type("BotUser", (), {"id": 999})()

    async def fake_count_replies(_message):
        return 2, [
            {"author": 999, "content": "previous answer"},
            {"author": 111, "content": "<@999> previous question"},
        ]

    monkeypatch.setattr(message_processing, "check_replies", lambda _message: True)
    monkeypatch.setattr(message_processing, "count_replies", fake_count_replies)

    content, tokens = asyncio.run(
        message_processing.decide_on_response(FakeMessage(), FakeClient(), locale="ru")
    )

    assert "одним участником" in content
    assert tokens == 0


@pytest.mark.parametrize("use_embed_fallback", [False, True])
def test_ai_reply_sends_native_discord_channel_mentions(use_embed_fallback):
    from src.modules.on_message_processing import gpt_bot_reply

    mention = "<#1101175501822890025>"
    code_examples = f"`channel = {mention}`\n```text\n`{mention}`\n```"
    reply = Mock(reply=AsyncMock())
    if use_embed_fallback:
        response = Mock(status=400, reason="Bad Request")
        reply.reply.side_effect = [gpt_bot_reply.discord.HTTPException(response, "Invalid Form Body"), None]

    asyncio.run(gpt_bot_reply._send_ai_reply_safely(
        reply, f"Try `{mention}` or `` {mention} ``. Already linked: {mention}.\n{code_examples}", locale="en",
    ))

    expected = f"Try {mention} or {mention}. Already linked: {mention}.\n{code_examples}"
    first_send = reply.reply.await_args_list[0]
    assert first_send.args == (expected,)
    assert first_send.kwargs["allowed_mentions"].to_dict() == {"parse": []}
    assert reply.reply.await_count == (2 if use_embed_fallback else 1)
    if use_embed_fallback:
        fallback = reply.reply.await_args.kwargs
        assert fallback["embed"].description == expected
        assert fallback["allowed_mentions"].to_dict() == {"parse": []}


def test_look_for_bot_reply_uses_transient_typing_and_replies_on_failure(monkeypatch):
    import src.modules.on_message_processing.gpt_bot_reply as gpt_bot_reply

    class FakeTyping:
        def __init__(self):
            self.entered = False
            self.exited = False

        async def __aenter__(self):
            self.entered = True

        async def __aexit__(self, exc_type, exc, tb):
            self.exited = True

    class FakeReplyChannel(FakeChannel):
        def __init__(self):
            self.typing_state = FakeTyping()

        def typing(self):
            return self.typing_state

    class FakeBotUser:
        pass

    class FakeMessageForReply:
        id = 111
        content = "@bot hello"
        guild = FakeGuild()

        def __init__(self):
            self.channel = FakeReplyChannel()
            self.replies = []

        async def reply(self, content, **kwargs):
            self.replies.append({"content": content, **kwargs})

    async def fake_check_bot_mention(_message, _client):
        return True

    async def fake_check_for_channel(_message, _client):
        return True, _message.channel

    async def fake_decide_on_response(_message, _client, **_kwargs):
        raise RuntimeError("provider failed")

    async def fake_get_server_locale(_server_id):
        return "en"

    message = FakeMessageForReply()
    monkeypatch.setattr(gpt_bot_reply, "check_bot_mention", fake_check_bot_mention)
    monkeypatch.setattr(gpt_bot_reply, "check_for_channel", fake_check_for_channel)
    monkeypatch.setattr(gpt_bot_reply, "decide_on_response", fake_decide_on_response)
    monkeypatch.setattr(gpt_bot_reply, "get_server_locale", fake_get_server_locale)

    asyncio.run(gpt_bot_reply.look_for_bot_reply(message, client=FakeBotUser()))

    assert message.channel.typing_state.entered is True
    assert message.channel.typing_state.exited is True
    assert message.replies == [
        {
            "content": tr("en", "ai_reply.failure"),
            "allowed_mentions": gpt_bot_reply.NO_AI_MENTIONS,
        }
    ]


def test_look_for_bot_reply_leaves_no_stale_message_when_cancelled(monkeypatch):
    import src.modules.on_message_processing.gpt_bot_reply as gpt_bot_reply

    class FakeTyping:
        def __init__(self):
            self.exited = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            self.exited = True

    class FakeChannelWithTyping(FakeChannel):
        def __init__(self):
            self.typing_state = FakeTyping()

        def typing(self):
            return self.typing_state

    class FakeMessageForReply:
        id = 111
        content = "@bot hello"
        guild = FakeGuild()

        def __init__(self):
            self.channel = FakeChannelWithTyping()
            self.replies = []

        async def reply(self, content, **kwargs):
            self.replies.append({"content": content, **kwargs})

    async def fake_check_bot_mention(_message, _client):
        return True

    async def fake_check_for_channel(_message, _client):
        return True, _message.channel

    async def fake_decide_on_response(_message, _client, **_kwargs):
        raise asyncio.CancelledError

    async def fake_get_server_locale(_server_id):
        return "en"

    message = FakeMessageForReply()
    monkeypatch.setattr(gpt_bot_reply, "check_bot_mention", fake_check_bot_mention)
    monkeypatch.setattr(gpt_bot_reply, "check_for_channel", fake_check_for_channel)
    monkeypatch.setattr(gpt_bot_reply, "decide_on_response", fake_decide_on_response)
    monkeypatch.setattr(gpt_bot_reply, "get_server_locale", fake_get_server_locale)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(gpt_bot_reply.look_for_bot_reply(message, client=object()))

    assert message.channel.typing_state.exited is True
    assert message.replies == []
