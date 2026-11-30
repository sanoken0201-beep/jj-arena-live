"""Regression tests for public gateway WebSocket relay termination."""
import asyncio
from unittest.mock import patch

from starlette.websockets import WebSocketState
import public_proxy as proxy


class Browser:
    headers = {}
    def __init__(self, disconnect=False):
        self.client_state = self.application_state = WebSocketState.CONNECTING
        self.disconnect = disconnect
        self.closed = []
        self.cancelled = False
        self.messages = []
    async def accept(self):
        self.client_state = self.application_state = WebSocketState.CONNECTED
    async def receive(self):
        if self.disconnect:
            self.client_state = WebSocketState.DISCONNECTED
            return {"type": "websocket.disconnect"}
        try:
            await asyncio.Future()
        finally:
            self.cancelled = True
    async def close(self, code):
        self.closed.append(code)
        self.application_state = WebSocketState.DISCONNECTED
    async def send_text(self, msg):
        self.messages.append(msg)


class Upstream:
    def __init__(self, code=1000, fail=False, block=False):
        self.close_code = code
        self.fail = fail
        self.block = block
        self.cancelled = False
        self.exited = False
        self.sent = False
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        self.exited = True
    def __aiter__(self):
        return self
    async def __anext__(self):
        if self.block:
            try:
                await asyncio.Future()
            finally:
                self.cancelled = True
        if self.fail:
            raise RuntimeError("simulated relay failure")
        if not self.sent:
            self.sent = True
            return "state"
        raise StopAsyncIteration


async def check(browser, upstream, expected):
    async def connect(*args):
        return upstream
    with patch.object(proxy, "_browser_websocket_allowed", return_value=True), patch.object(proxy, "_connect_upstream_ws", connect):
        await asyncio.wait_for(proxy.proxy_websocket(browser, "tables/test"), timeout=3)
    assert browser.closed == expected, (browser.closed, expected)
    assert upstream.exited


async def main():
    browser, upstream = Browser(), Upstream(1001)
    await check(browser, upstream, [1001])
    assert browser.messages == ["state"] and browser.cancelled
    await check(Browser(), Upstream(1006), [1011])
    await check(Browser(), Upstream(fail=True), [1011])
    browser, upstream = Browser(disconnect=True), Upstream(block=True)
    await check(browser, upstream, [])
    assert upstream.cancelled
    print("JJ_GATEWAY_WS_RELAY_OK")


if __name__ == "__main__":
    asyncio.run(main())
