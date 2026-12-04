from unittest.mock import AsyncMock

from digital_life.adapters.channels.discord import DiscordAdapter
from digital_life.adapters.channels.models import Account, Conversation


def test_discord_channel_discovery_normalization_and_safe_send():
    import asyncio

    account = Account(
        "character",
        "discord-account",
        "discord",
        "123",
        (Conversation("channel:789", "channel", "789", allow_outbound=True),),
    )
    adapter = DiscordAdapter(account, "fixture-token")
    data = {
        "/users/@me": {"id": "123", "bot": True},
        "/users/@me/guilds?limit=200": [{"id": "567"}],
        "/guilds/567/channels": [
            {"id": "789", "type": 0, "name": "测试频道"},
            {"id": "791", "type": 2, "name": "语音频道"},
        ],
        "/channels/789/messages": {"id": "935"},
    }
    wire = AsyncMock(side_effect=lambda method, route, body=None: (200, data[route]))
    object.__setattr__(adapter, "request", wire)
    asyncio.run(adapter.verify_account())
    assert asyncio.run(adapter.discover_conversations()) == [
        {"kind": "channel", "platform_chat_id": "789", "title": "测试频道"},
    ]
    inbound = adapter.normalize(
        {
            "_discord_event": "MESSAGE_CREATE",
            "guild_id": "567",
            "channel_id": "789",
            "id": "900",
            "author": {"id": "111"},
            "timestamp": "2026-12-04T01:00:00+00:00",
            "content": "你好",
        }
    )
    assert inbound and inbound.inbound(account)["content"]["text"] == "你好"
    edit = adapter.normalize(
        {
            "_discord_event": "MESSAGE_UPDATE",
            "channel_id": "789",
            "id": "900",
            "edited_timestamp": "2026-12-04T01:00:01+00:00",
            "content": "修改",
        }
    )
    assert edit and edit.kind == "edited" and edit.route == inbound.route
    removed = {"_discord_event": "MESSAGE_DELETE", "channel_id": "789", "id": "900"}
    assert adapter.normalize(removed) == adapter.normalize(removed)
    action, body = adapter.prepare(inbound.route, {"text": "@everyone", "media_refs": []}, "900")
    assert body["allowed_mentions"] == {"parse": [], "replied_user": False}
    assert body["message_reference"]["message_id"] == "900"
    assert asyncio.run(adapter.dispatch(action, body, "abc")).message_id == "935"
