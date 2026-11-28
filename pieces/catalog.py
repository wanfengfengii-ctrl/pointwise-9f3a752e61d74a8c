from dataclasses import dataclass

from pieces.revisions import init_piece_revisions, insert_piece_revision, read_piece_revision
from workbench import Problem, atomic, identifier


@dataclass(frozen=True)
class PieceRef:
    show: str
    piece_id: str

    def __post_init__(self):
        identifier(self.show, '展样号')
        identifier(self.piece_id, '片号')

    @property
    def token(self):
        return f'{self.show}/{self.piece_id}'

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str) or value.count('/') != 1:
            raise Problem(400, '片引用格式应为展样号/片号')
        return cls(*value.split('/'))


def init_piece_catalog(conn):
    init_piece_revisions(conn)
    conn.execute('''CREATE TABLE IF NOT EXISTS piece_catalog (
        show TEXT NOT NULL,
        piece_id TEXT NOT NULL,
        current_revision INTEGER NOT NULL REFERENCES piece_revisions(revision),
        PRIMARY KEY (show, piece_id)
    )''')


def register_piece(conn, ref, faces, pattern):
    with atomic(conn):
        revision = insert_piece_revision(conn, ref.show, ref.piece_id, faces, pattern)
        conn.execute('''INSERT INTO piece_catalog(show, piece_id, current_revision) VALUES (?, ?, ?)
                        ON CONFLICT(show, piece_id) DO UPDATE SET current_revision = excluded.current_revision''',
                     (ref.show, ref.piece_id, revision.revision))
        return revision


def _current_number(conn, ref):
    row = conn.execute('''SELECT current_revision FROM piece_catalog
                          WHERE show = ? AND piece_id = ?''', (ref.show, ref.piece_id)).fetchone()
    if row is None:
        raise Problem(404, f'未知布片 {ref.token}')
    return row[0]


def resolve_piece(conn, ref):
    _current_number(conn, ref)
    return ref


def current_piece_revision(conn, ref):
    return read_piece_revision(conn, _current_number(conn, ref))


def list_show_pieces(conn, show):
    rows = conn.execute('''SELECT current_revision FROM piece_catalog
                           WHERE show = ? ORDER BY piece_id''', (show,)).fetchall()
    return tuple(read_piece_revision(conn, revision) for (revision,) in rows)


def list_shows(conn):
    return tuple(show for (show,) in conn.execute('SELECT DISTINCT show FROM piece_catalog ORDER BY show'))
