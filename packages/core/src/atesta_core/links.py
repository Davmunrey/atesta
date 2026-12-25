"""What depends on what, across records (linked-records spec)."""

from collections import deque
from collections.abc import Hashable, Iterable, Mapping


def dependents[Id: Hashable](
    depends_on: Mapping[Id, Iterable[Id]], failed: Iterable[Id]
) -> dict[Id, list[Id]]:
    """Everything that depends on what failed, directly or not, with what it goes through: the
    shortest way, from the first record after the one that failed to the last before this one.
    An empty way is a direct dependency. What failed is not in the answer."""
    users: dict[Id, list[Id]] = {}
    for node, lowers in depends_on.items():
        for lower in lowers:
            users.setdefault(lower, []).append(node)
    start = list(dict.fromkeys(failed))
    seen = set(start)
    out: dict[Id, list[Id]] = {}
    pending = deque((user, list[Id]()) for node in start for user in users.get(node, ()))
    while pending:
        node, way = pending.popleft()
        if node in seen:
            continue
        seen.add(node)
        out[node] = way
        pending.extend((user, [*way, node]) for user in users.get(node, ()))
    return out
