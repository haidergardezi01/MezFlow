"""Each live event reaches a socket exactly once (Redis up or down)."""
import pytest

from app.services.realtime import KDSConnectionManager


class _Sock:
    def __init__(self):
        self.sent = []

    async def accept(self):
        pass

    async def send_text(self, text):
        self.sent.append(text)


class _Redis:
    def __init__(self, ok):
        self.ok, self.published = ok, []

    async def publish(self, channel, payload):
        if not self.ok:
            raise ConnectionError("redis down")
        self.published.append(payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("redis_up, local_copies, redis_copies", [(True, 0, 1), (False, 1, 0)])
async def test_one_copy_per_event(redis_up, local_copies, redis_copies):
    mgr = KDSConnectionManager()
    sock = _Sock()
    await mgr.connect("r1", sock)
    mgr._redis_client = _Redis(redis_up)
    await mgr.publish_event("r1", {"event": "NEW_ORDER"})
    # With Redis the socket's own Redis listener delivers it; without, it is sent directly
    assert len(sock.sent) == local_copies
    assert len(mgr._redis_client.published) == redis_copies
