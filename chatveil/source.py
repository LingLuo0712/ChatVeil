"""Trusted source boundary. Input is an authorized in-memory batch, never a database."""

from .channel import Channel
from .vault import require


def submit(socket_path, messages):
    """Return committed count only. Keep source cursor unchanged on any exception."""
    wire = Channel(socket_path)
    try:
        rows = [
            dict(
                chat=m.chat,
                source_id=m.source_id,
                at=m.at,
                text=m.text,
                identities=[[a, b, v] for (a, b), v in m.identities.items()],
            )
            for m in messages
        ]
        reply = wire.call("submit", messages=rows)
        require(type(reply.get("added")) is int)
        return reply["added"]
    finally:
        wire.close()
