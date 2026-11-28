from dataclasses import dataclass

from workbench import text


@dataclass(frozen=True)
class PieceFaces:
    front: str
    back: str


def validate_faces(front, back):
    return PieceFaces(text(front, '正面说明', 500), text(back, '反面说明', 500))
