from collections import defaultdict, deque
from dataclasses import dataclass

from workbench import Problem

SAME = 0
REVERSED = 1
FACE_NAMES = ('same', 'reversed')
FACE_CHOICES = (('same', '同向'), ('reversed', '反向'))


@dataclass(frozen=True)
class OrientationResult:
    status: str
    relation: int | None = None
    path: tuple[str, ...] = ()
    conflict: tuple[str, ...] = ()


def face_value(value):
    if value not in FACE_NAMES:
        raise Problem(400, '缝面须为 same（同向）或 reversed（反向）')
    return FACE_NAMES.index(value)


def face_label(value):
    return FACE_CHOICES[face_value(value)][1]


def _path(previous, node):
    numbers = []
    while node in previous:
        node, number = previous[node]
        numbers.append(number)
    return tuple(reversed(numbers))


def solve_orientation(edges, left, right):
    graph = defaultdict(list)
    for number, first, second, value in edges:
        graph[first].append((number, second, value))
        graph[second].append((number, first, value))
    values = {left: SAME}
    previous = {}
    queue = deque([left])
    conflict = None
    while queue:
        first = queue.popleft()
        for number, second, value in sorted(graph[first]):
            expected = values[first] ^ value
            if second in values:
                if values[second] != expected and conflict is None:
                    conflict = (first, second, number)
                continue
            values[second] = expected
            previous[second] = (first, number)
            queue.append(second)
    if right not in values:
        return OrientationResult('missing')
    if conflict is not None:
        first, second, number = conflict
        first_path = _path(previous, first)
        second_path = _path(previous, second)
        common = 0
        while common < min(len(first_path), len(second_path)) and first_path[common] == second_path[common]:
            common += 1
        witness = (*first_path[common:], number, *reversed(second_path[common:]))
        return OrientationResult('conflict', conflict=witness)
    return OrientationResult('resolved', values[right], _path(previous, right))
