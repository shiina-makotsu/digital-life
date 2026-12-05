"""在本地控制一次输入心跳的提交与终止。"""

import logging
from threading import Lock
from time import monotonic

LOG = logging.getLogger(__name__)


class TypingPulse:
    def __init__(self, generation: str, remaining_seconds: float) -> None:
        self.generation = generation
        self._deadline = monotonic() + remaining_seconds
        self._lock = Lock()
        self._closed = False
        self._submitted = False
        self._finished = False

    def submit(self) -> bool:
        with self._lock:
            if self._closed or self._submitted or monotonic() >= self._deadline:
                return False
            self._submitted = True
            return True

    def finish(self) -> None:
        with self._lock:
            self._finished = True

    def close(self) -> None:
        with self._lock:
            if not self._closed and self._submitted and not self._finished:
                # 已交给网络层的请求可能仍抵达平台。下一轮拥有自己的闸门，不受此关闭影响。
                LOG.debug("typing generation %s closed with a submitted pulse", self.generation)
            self._closed = True
