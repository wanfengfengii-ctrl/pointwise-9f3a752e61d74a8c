from dataclasses import dataclass

from pieces.catalog import PieceRef, resolve_piece
from workbench import Problem, atomic, identifier


@dataclass(frozen=True)
class RequiredSeam:
    show: str
    left: str
    right: str

    @property
    def key(self):
        return self.left, self.right


def seam_key(left, right):
    first = identifier(left, '起始片')
    second = identifier(right, '结束片')
    if first == second:
        raise Problem(400, '接缝须连接两片不同布片')
    return (first, second) if first < second else (second, first)


def init_requirements(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS show_requirements (
        show TEXT NOT NULL,
        left_piece TEXT NOT NULL,
        right_piece TEXT NOT NULL,
        PRIMARY KEY(show, left_piece, right_piece),
        CHECK(left_piece < right_piece),
        FOREIGN KEY(show, left_piece) REFERENCES piece_catalog(show, piece_id),
        FOREIGN KEY(show, right_piece) REFERENCES piece_catalog(show, piece_id)
    )''')


def install_show_requirements(conn, show, pairs):
    identifier(show, '展样号')
    keys = set()
    for pair in pairs:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise Problem(400, '每条必展接缝须包含两个片号')
        keys.add(seam_key(*pair))
    if not keys:
        raise Problem(400, '工作单须至少有一条必展接缝')
    expected = tuple(RequiredSeam(show, left, right) for left, right in sorted(keys))
    with atomic(conn):
        prior = list_required_seams(conn, show)
        if prior:
            if prior != expected:
                raise Problem(409, '该展样的必展工作单已经固定')
            return prior
        for requirement in expected:
            resolve_piece(conn, PieceRef(show, requirement.left))
            resolve_piece(conn, PieceRef(show, requirement.right))
        conn.executemany('INSERT INTO show_requirements(show, left_piece, right_piece) VALUES (?, ?, ?)',
                         ((item.show, item.left, item.right) for item in expected))
        return expected


def list_required_seams(conn, show):
    return tuple(RequiredSeam(*row) for row in conn.execute(
        '''SELECT show, left_piece, right_piece FROM show_requirements
           WHERE show = ? ORDER BY left_piece, right_piece''', (show,)))
