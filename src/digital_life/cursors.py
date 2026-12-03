import base64
import json
from dataclasses import dataclass, field
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken


@dataclass(frozen=True)
class CursorScope:
    subject: str
    character: str
    revision: int


@dataclass(frozen=True)
class CursorCodec:
    key: bytes = field(repr=False)
    lifetime_seconds: int = 86400

    def encode(self, scope: CursorScope, sequence: int, now: datetime) -> str:
        payload = [scope.subject, scope.character, scope.revision, sequence]
        return (
            Fernet(self.key)
            .encrypt_at_time(json.dumps(payload).encode(), int(now.timestamp()))
            .decode()
        )

    def decode(self, token: str, scope: CursorScope, now: datetime) -> int | None:
        if len(token) > 2048:
            return None
        try:
            encoded = token.encode()
            binary = base64.b64decode(encoded, altchars=b"-_", validate=True)
            if base64.urlsafe_b64encode(binary) != encoded:
                return None
            plain = Fernet(self.key).decrypt_at_time(
                encoded, self.lifetime_seconds, int(now.timestamp())
            )
            subject, character, revision, position = json.loads(plain)
        except (InvalidToken, ValueError, TypeError):
            return None
        if (subject, character, revision) != (scope.subject, scope.character, scope.revision):
            return None
        return position if type(position) is int and position >= 0 else None
