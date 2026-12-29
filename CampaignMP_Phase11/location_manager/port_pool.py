from __future__ import annotations


class PortPool:
    """Allocate UDP ports for location instances. Future :2 instances get next free."""

    def __init__(self, base: int = 7250, span: int = 200) -> None:
        self.base = int(base)
        self.span = int(span)
        self._used: dict[str, int] = {}  # instance_key -> port
        self._ports: set[int] = set()

    def preferred_port(self, mp_scene: str, instance_id: int = 1) -> int:
        # Stable mapping for instance 1 of known prewarm scenes stays near base.
        if instance_id == 1 and mp_scene:
            # hash-stable within span but keep town_6_castle on base when possible
            if mp_scene == "town_6_castle":
                return self.base
            h = sum(ord(c) for c in mp_scene) % max(1, self.span - 1)
            return self.base + 1 + h
        return self.base + ((instance_id * 17) % self.span)

    def allocate(self, instance_key: str, preferred: int | None = None) -> int:
        if instance_key in self._used:
            return self._used[instance_key]
        start = preferred if preferred is not None else self.base
        for i in range(self.span):
            port = self.base + ((start - self.base + i) % self.span)
            if port not in self._ports:
                self._ports.add(port)
                self._used[instance_key] = port
                return port
        raise RuntimeError("port pool exhausted")

    def release(self, instance_key: str) -> None:
        port = self._used.pop(instance_key, None)
        if port is not None:
            self._ports.discard(port)

    def get(self, instance_key: str) -> int | None:
        return self._used.get(instance_key)
