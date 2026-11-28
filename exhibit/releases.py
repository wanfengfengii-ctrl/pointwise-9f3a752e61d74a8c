from dataclasses import asdict, dataclass

from exhibit.completeness import calculate_coverage
from issue.ledger import read_issuance
from pieces.revisions import read_piece_revision
from workbench import Problem, atomic, identifier


@dataclass(frozen=True)
class ShowSeam:
    seam: tuple[str, str]
    ticket_id: str
    issuance: str
    receipt_id: str
    operation: str
    face: str
    left_revision: int
    right_revision: int


@dataclass(frozen=True)
class ShowItem:
    item_id: str
    show: str
    seams: tuple[ShowSeam, ...]

    def data(self, conn):
        rows = []
        for seam in self.seams:
            original = read_issuance(conn, seam.ticket_id)
            rows.append({**asdict(seam), 'left': asdict(read_piece_revision(conn, seam.left_revision)),
                         'right': asdict(read_piece_revision(conn, seam.right_revision)),
                         'measure_revision': original.measure_revision,
                         'evidence': [asdict(row) for row in original.evidence]})
        return {'item_id': self.item_id, 'show': self.show, 'seams': rows}


def init_releases(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS show_items (
        serial INTEGER PRIMARY KEY,
        item_id TEXT UNIQUE NOT NULL,
        show TEXT NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS show_item_seams (
        item_id TEXT NOT NULL REFERENCES show_items(item_id),
        left_piece TEXT NOT NULL,
        right_piece TEXT NOT NULL,
        ticket_id TEXT NOT NULL REFERENCES issuances(ticket_id),
        issuance TEXT NOT NULL,
        receipt_id TEXT NOT NULL REFERENCES received_receipts(receipt_id),
        operation TEXT NOT NULL,
        face TEXT NOT NULL,
        left_revision INTEGER NOT NULL REFERENCES piece_revisions(revision),
        right_revision INTEGER NOT NULL REFERENCES piece_revisions(revision),
        PRIMARY KEY(item_id, left_piece, right_piece)
    )''')


def release_show(conn, show):
    identifier(show, '展样号')
    with atomic(conn):
        coverage = calculate_coverage(conn, show)
        if not coverage.ready:
            labels = '、'.join(f'{seam.left}–{seam.right}' for seam in coverage.missing)
            message = f'欠缝 {labels}' if labels else '尚未安装必展接缝工作单'
            raise Problem(409, message, coverage=coverage.data())
        serial = conn.execute('SELECT COALESCE(MAX(serial), 0) + 1 FROM show_items').fetchone()[0]
        item_id = f'E{serial:06d}'
        conn.execute('INSERT INTO show_items(serial, item_id, show) VALUES (?, ?, ?)', (serial, item_id, show))
        rows = []
        for seam, received in coverage.matched:
            receipt = received.receipt
            row = (item_id, seam.left, seam.right, receipt.ticket_id, receipt.issuance, receipt.receipt_id,
                   receipt.operation, receipt.face, receipt.left_revision, receipt.right_revision)
            rows.append(row)
        conn.executemany('''INSERT INTO show_item_seams(item_id, left_piece, right_piece, ticket_id, issuance,
                            receipt_id, operation, face, left_revision, right_revision)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', rows)
        return lookup_show(conn, item_id)


def lookup_show(conn, item_id):
    identifier(item_id, '展件号')
    row = conn.execute('SELECT show FROM show_items WHERE item_id = ?', (item_id,)).fetchone()
    if row is None:
        raise Problem(404, '未知展件')
    details = conn.execute('''SELECT left_piece, right_piece, ticket_id, issuance, receipt_id, operation,
                              face, left_revision, right_revision FROM show_item_seams
                              WHERE item_id = ? ORDER BY left_piece, right_piece''', (item_id,))
    return ShowItem(item_id, row[0], tuple(ShowSeam((left, right), *data) for left, right, *data in details))


def list_show_items(conn, show):
    rows = conn.execute('SELECT item_id FROM show_items WHERE show = ? ORDER BY serial', (show,))
    return tuple(item_id for (item_id,) in rows)
