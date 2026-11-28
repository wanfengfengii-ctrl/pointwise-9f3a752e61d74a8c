from dataclasses import dataclass

from measure.orientation import face_value
from measure.revisions import advance_measure_revision, init_measure_revisions
from pieces.catalog import resolve_piece
from workbench import Problem, atomic, identifier, object_fields


@dataclass(frozen=True)
class Observation:
    show: str
    number: str
    left: str
    right: str
    face: str

    @classmethod
    def from_data(cls, value):
        data = object_fields(value, 'show', 'number', 'left', 'right', 'face')
        first = identifier(data['left'], '量测起始片')
        second = identifier(data['right'], '量测结束片')
        if first == second:
            raise Problem(400, '量测须连接不同布片')
        face_value(data['face'])
        return cls(identifier(data['show'], '展样号'), identifier(data['number'], '量测原号'),
                   first, second, data['face'])

    def edge(self):
        return self.number, self.left, self.right, face_value(self.face)


def init_observations(conn):
    init_measure_revisions(conn)
    conn.execute('''CREATE TABLE IF NOT EXISTS observations (
        show TEXT NOT NULL,
        number TEXT NOT NULL,
        left_piece TEXT NOT NULL,
        right_piece TEXT NOT NULL,
        face TEXT NOT NULL CHECK(face IN ('same','reversed')),
        PRIMARY KEY(show, number),
        FOREIGN KEY(show, left_piece) REFERENCES piece_catalog(show, piece_id),
        FOREIGN KEY(show, right_piece) REFERENCES piece_catalog(show, piece_id)
    )''')


def validate_pair(conn, show, left, right):
    resolve_piece(conn, left)
    resolve_piece(conn, right)
    if left.show != show or right.show != show:
        raise Problem(409, '两片须属于当前展样')
    if left == right:
        raise Problem(400, '请选择两片不同布片')


def record_observation(conn, show, number, left, right, face):
    observation = Observation.from_data({'show': show, 'number': number, 'left': left.piece_id,
                                         'right': right.piece_id, 'face': face})
    with atomic(conn):
        validate_pair(conn, show, left, right)
        cursor = conn.execute('''INSERT INTO observations(show, number, left_piece, right_piece, face)
                                 VALUES (?, ?, ?, ?, ?) ON CONFLICT(show, number) DO NOTHING''',
                              (show, number, observation.left, observation.right, face))
        if cursor.rowcount != 1:
            raise Problem(409, f'量测原号 {number} 已登记')
        revision = advance_measure_revision(conn, show, number)
    return observation, revision


def read_observation(conn, show, number):
    row = conn.execute('''SELECT show, number, left_piece, right_piece, face FROM observations
                          WHERE show = ? AND number = ?''', (show, number)).fetchone()
    if row is None:
        raise Problem(404, '未知量测原号')
    return Observation(*row)


def read_revision_observations(conn, revision):
    return tuple(read_observation(conn, revision.show, number) for number in revision.observation_numbers)
