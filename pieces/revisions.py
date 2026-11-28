from dataclasses import dataclass

from pieces.faces import validate_faces
from workbench import Problem, identifier, object_fields, positive, text


@dataclass(frozen=True)
class PieceRevision:
    revision: int
    show: str
    piece_id: str
    front: str
    back: str
    pattern: str

    @classmethod
    def from_data(cls, value):
        data = object_fields(value, 'revision', 'show', 'piece_id', 'front', 'back', 'pattern')
        faces = validate_faces(data['front'], data['back'])
        return cls(positive(data['revision'], '片修订号'), identifier(data['show'], '展样号'),
                   identifier(data['piece_id'], '片号'), faces.front, faces.back,
                   text(data['pattern'], '图样'))


def init_piece_revisions(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS piece_revisions (
        revision INTEGER PRIMARY KEY,
        show TEXT NOT NULL,
        piece_id TEXT NOT NULL,
        front TEXT NOT NULL,
        back TEXT NOT NULL,
        pattern TEXT NOT NULL
    )''')


def insert_piece_revision(conn, show, piece_id, faces, pattern):
    faces = validate_faces(faces.front, faces.back)
    pattern = text(pattern, '图样')
    row = conn.execute('''INSERT INTO piece_revisions(show, piece_id, front, back, pattern)
                          VALUES (?, ?, ?, ?, ?)''', (show, piece_id, faces.front, faces.back, pattern))
    return PieceRevision(row.lastrowid, show, piece_id, faces.front, faces.back, pattern)


def read_piece_revision(conn, revision):
    row = conn.execute('''SELECT revision, show, piece_id, front, back, pattern
                          FROM piece_revisions WHERE revision = ?''', (revision,)).fetchone()
    if row is None:
        raise Problem(404, '未知片修订')
    return PieceRevision(*row)
