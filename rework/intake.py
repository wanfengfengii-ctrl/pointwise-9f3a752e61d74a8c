from dataclasses import asdict, dataclass

from exhibit.requirements import seam_key
from measure.orientation import REVERSED, face_value
from rework.groups import read_group
from rework.packages import decode_group, up_label
from rework.sealed import decode_seal, encode_seal, seal_digest
from workbench import Problem, atomic, identifier


def init_rework_intake(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS rework_received_seals (
        group_id TEXT PRIMARY KEY REFERENCES rework_groups(group_id),
        sealed TEXT NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS rework_items (
        serial INTEGER PRIMARY KEY,
        item_id TEXT UNIQUE NOT NULL,
        group_id TEXT UNIQUE NOT NULL REFERENCES rework_groups(group_id),
        sealed TEXT NOT NULL
    )''')


def _check_against_group(package, sealed):
    if sealed.digest != seal_digest(sealed.basis()):
        raise Problem(409, '封交件的朝向与在件记录不相互对应')
    frozen = package.piece_map()
    ups = {}
    for piece in sealed.pieces:
        known = frozen.get(piece.piece_id)
        if known is None or known.revision != piece.revision:
            raise Problem(409, '封交件片修订与开组冻结不符')
        ups[piece.piece_id] = piece.up
    if set(ups) != set(frozen):
        raise Problem(409, '封交件布片与开组冻结不符')
    tickets = package.ticket_map()
    for entry in sealed.active:
        ticket = tickets.get(entry.ticket_id)
        if ticket is None:
            raise Problem(409, '封交件在件原单不属于本组')
        differs = ups[ticket.left.piece_id] != ups[ticket.right.piece_id]
        if differs != (face_value(ticket.face) == REVERSED):
            raise Problem(409, '封交件在件与朝向记录相冲突')


def coverage_for(package, sealed):
    active_tickets = {entry.ticket_id for entry in sealed.active}
    missing = sorted(seam_key(ticket.left.piece_id, ticket.right.piece_id)
                     for ticket in package.tickets if ticket.ticket_id not in active_tickets)
    ups = {piece.piece_id: piece.up for piece in sealed.pieces}
    required = package.required
    actual = ups[required.piece_id]
    return {'missing': [list(pair) for pair in missing], 'required_face': required.data(),
            'actual_up': actual, 'ready': not missing and actual == required.up}


def receive_seal(conn, group_id, raw):
    package = read_group(conn, group_id)
    sealed = decode_seal(raw)
    if sealed.group_id != package.group_id:
        raise Problem(409, '封交件错归：不属于本返缝组')
    _check_against_group(package, sealed)
    encoded = encode_seal(sealed)
    with atomic(conn):
        row = conn.execute('SELECT sealed FROM rework_received_seals WHERE group_id = ?',
                           (package.group_id,)).fetchone()
        if row is None:
            conn.execute('INSERT INTO rework_received_seals(group_id, sealed) VALUES (?, ?)',
                         (package.group_id, encoded))
        elif row[0] != encoded:
            raise Problem(409, '本组已点收内容不同的封交件')
    return package, sealed


def read_received_seal(conn, group_id):
    row = conn.execute('SELECT sealed FROM rework_received_seals WHERE group_id = ?', (group_id,)).fetchone()
    return decode_seal(row[0]) if row else None


@dataclass(frozen=True)
class ReworkItem:
    item_id: str
    package: object
    sealed: object

    def data(self):
        tickets = self.package.ticket_map()
        frozen = self.package.piece_map()
        ups = {piece.piece_id: piece.up for piece in self.sealed.pieces}
        pieces = [{**asdict(frozen[piece.piece_id]), 'up': piece.up}
                  for piece in sorted(self.sealed.pieces, key=lambda row: row.piece_id)]
        active = []
        for entry in sorted(self.sealed.active, key=lambda row: row.ticket_id):
            ticket = tickets[entry.ticket_id]
            active.append({'ticket_id': ticket.ticket_id, 'issuance': ticket.issuance,
                           'operation': entry.operation, 'receipt_id': entry.receipt_id,
                           'face': ticket.face, 'measure_revision': ticket.measure_revision,
                           'left': asdict(ticket.left), 'right': asdict(ticket.right),
                           'evidence': [asdict(row) for row in ticket.evidence]})
        return {'item_id': self.item_id, 'group_id': self.package.group_id, 'seal_id': self.sealed.seal_id,
                'show': self.package.show, 'required': self.package.required.data(),
                'pieces': pieces, 'active': active}


def _read_item_row(conn, where, key):
    row = conn.execute(f'''SELECT i.item_id, i.sealed, g.package FROM rework_items i
                           JOIN rework_groups g ON g.group_id = i.group_id WHERE {where}''',
                       (key,)).fetchone()
    if row is None:
        return None
    return ReworkItem(row[0], decode_group(row[2]), decode_seal(row[1]))


def release_group(conn, group_id):
    package = read_group(conn, group_id)
    with atomic(conn):
        existing = _read_item_row(conn, 'i.group_id = ?', package.group_id)
        if existing is not None:
            return existing, False
        sealed = read_received_seal(conn, package.group_id)
        if sealed is None:
            raise Problem(409, '该返缝组尚未点收封交件')
        coverage = coverage_for(package, sealed)
        if coverage['missing']:
            labels = '、'.join('–'.join(pair) for pair in coverage['missing'])
            raise Problem(409, f'欠缝 {labels}', coverage=coverage)
        required = package.required
        if coverage['actual_up'] != required.up:
            raise Problem(409, f'错面 {required.piece_id}：实为{up_label(coverage["actual_up"])}，'
                               f'须{up_label(required.up)}', coverage=coverage)
        serial = conn.execute('SELECT COALESCE(MAX(serial), 0) + 1 FROM rework_items').fetchone()[0]
        item_id = f'W{serial:06d}'
        conn.execute('INSERT INTO rework_items(serial, item_id, group_id, sealed) VALUES (?, ?, ?, ?)',
                     (serial, item_id, package.group_id, encode_seal(sealed)))
        return ReworkItem(item_id, package, sealed), True


def lookup_item(conn, item_id):
    item = _read_item_row(conn, 'i.item_id = ?', identifier(item_id, '展件号'))
    if item is None:
        raise Problem(404, '未知返缝展件')
    return item


def find_group_item(conn, group_id):
    return _read_item_row(conn, 'i.group_id = ?', group_id)
