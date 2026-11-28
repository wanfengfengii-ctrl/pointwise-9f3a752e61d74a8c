import json
from dataclasses import dataclass

from workbench import Problem, atomic, json_text


@dataclass(frozen=True)
class MeasureRevision:
    show: str
    revision: int
    observation_numbers: tuple[str, ...]


def init_measure_revisions(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS measure_revisions (
        revision INTEGER PRIMARY KEY,
        show TEXT NOT NULL,
        observations TEXT NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS measure_work (
        show TEXT PRIMARY KEY,
        revision INTEGER NOT NULL REFERENCES measure_revisions(revision)
    )''')


def read_measure_revision(conn, show, revision):
    row = conn.execute('''SELECT observations FROM measure_revisions
                          WHERE show = ? AND revision = ?''', (show, revision)).fetchone()
    if row is None:
        raise Problem(404, '未知校样修订')
    return MeasureRevision(show, revision, tuple(json.loads(row[0])))


def current_measure_revision(conn, show):
    row = conn.execute('SELECT revision FROM measure_work WHERE show = ?', (show,)).fetchone()
    return read_measure_revision(conn, show, row[0]) if row else None


def advance_measure_revision(conn, show, observation_number):
    with atomic(conn):
        prior = current_measure_revision(conn, show)
        members = (*prior.observation_numbers, observation_number) if prior else (observation_number,)
        cursor = conn.execute('INSERT INTO measure_revisions(show, observations) VALUES (?, ?)',
                              (show, json_text(members)))
        revision = cursor.lastrowid
        conn.execute('''INSERT INTO measure_work(show, revision) VALUES (?, ?)
                        ON CONFLICT(show) DO UPDATE SET revision = excluded.revision''', (show, revision))
        return MeasureRevision(show, revision, members)
