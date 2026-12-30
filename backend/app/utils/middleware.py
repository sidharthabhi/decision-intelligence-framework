from fastapi import HTTPException


class BodySizeLimit:
    """Reject request bodies over `max_bytes` while they arrive.

    FastAPI reads the body before it checks the token, so without this anyone
    could make the server store huge uploads.
    """

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(status_code=413, detail="Request is too large")
            return message

        await self.app(scope, limited_receive, send)
