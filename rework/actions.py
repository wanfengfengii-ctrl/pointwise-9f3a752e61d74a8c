import json
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

from measure.orientation import REVERSED, face_value
from rework.packages import decode_group, encode_group
from rework.receipts import decode_receipt, encode_receipt, make_receipt
from rework.sealed import SealActive, SealPiece, encode_seal, make_seal
from workbench import Problem, atomic, identifier, json_text, text

ACTIONS = ('flip', 'sew', 'undo', 'seal')


def init_rework_store(conn):
    with atomic(conn):
        conn.execute('''CREATE TABLE IF NOT EXISTS rework_groups (
            group_id TEXT PRIMARY KEY,
            package TEXT NOT NULL,
            seen INTEGER NOT NULL,
            ups TEXT NOT NULL,
            seal_id TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS rework_receipts (
            receipt_id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL REFERENCES rework_groups(group_id),
            ticket_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            active INTEGER NOT NULL,
            receipt TEXT NOT NULL
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS rework_operations (
            group_id TEXT NOT NULL REFERENCES rework_groups(group_id),
            operation TEXT NOT NULL,
            action TEXT NOT NULL,
            object TEXT NOT NULL,
            seen TEXT NOT NULL,
            result TEXT NOT NULL,
            PRIMARY KEY (group_id, operation)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS rework_seals (
            seal_id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL REFERENCES rework_groups(group_id),
            sealed TEXT NOT NULL
        )''')


class ActionRejected(Exception):
    def __init__(self, state, message):
        super().__init__(message)
        self.state = state


@dataclass(frozen=True)
class ReworkState:
    package: object
    seen: str
    ups: dict
    active: tuple
    seal_id: str | None

    @property
    def sealed(self):
        return self.seal_id is not None

    def blocks(self):
        tickets = self.package.ticket_map()
        parent = {piece_id: piece_id for piece_id in self.package.piece_map()}

        def find(piece_id):
            while parent[piece_id] != piece_id:
                parent[piece_id] = parent[parent[piece_id]]
                piece_id = parent[piece_id]
            return piece_id

        for receipt in self.active:
            ticket = tickets[receipt.ticket_id]
            first, second = find(ticket.left.piece_id), find(ticket.right.piece_id)
            if first != second:
                parent[first] = second
        members = defaultdict(list)
        for piece_id in self.package.piece_map():
            members[find(piece_id)].append(piece_id)
        return sorted((sorted(group) for group in members.values()), key=lambda group: group[0])

    def data(self):
        return {'group_id': self.package.group_id, 'seen': self.seen, 'blocks': self.blocks(),
                'pieces': [{'piece_id': piece.piece_id, 'revision': piece.revision,
                            'up': self.ups[piece.piece_id]} for piece in self.package.pieces],
                'active': [{'ticket_id': receipt.ticket_id, 'operation': receipt.operation,
                            'receipt_id': receipt.receipt_id}
                           for receipt in sorted(self.active, key=lambda row: row.ticket_id)],
                'sealed': self.sealed}


def load_group(conn, raw):
    package = decode_group(raw)
    with atomic(conn):
        row = conn.execute('SELECT package FROM rework_groups WHERE group_id = ?',
                           (package.group_id,)).fetchone()
        if row is None:
            ups = {piece.piece_id: 'front' for piece in package.pieces}
            conn.execute('INSERT INTO rework_groups(group_id, package, seen, ups, seal_id) VALUES (?, ?, 1, ?, NULL)',
                         (package.group_id, encode_group(package), json_text(ups)))
        elif decode_group(row[0]) != package:
            raise Problem(409, '同号组件已有不同内容')
    return package


def read_state(conn, group_id):
    group_id = identifier(group_id, '组号')
    row = conn.execute('SELECT package, seen, ups, seal_id FROM rework_groups WHERE group_id = ?',
                       (group_id,)).fetchone()
    if row is None:
        raise Problem(404, '未知返缝组')
    receipts = tuple(decode_receipt(raw) for (raw,) in conn.execute(
        'SELECT receipt FROM rework_receipts WHERE group_id = ? AND active = 1 ORDER BY ticket_id', (group_id,)))
    return ReworkState(decode_group(row[0]), str(row[1]), json.loads(row[2]), receipts, row[3])


def list_groups(conn):
    return tuple(group_id for (group_id,) in conn.execute('SELECT group_id FROM rework_groups ORDER BY group_id'))


def list_receipts(conn, group_id):
    rows = conn.execute('''SELECT receipt, active FROM rework_receipts
                           WHERE group_id = ? ORDER BY rowid''', (group_id,))
    return tuple((decode_receipt(raw), bool(active)) for raw, active in rows)


def list_operations(conn, group_id):
    rows = conn.execute('''SELECT operation, action, object, result FROM rework_operations
                           WHERE group_id = ? ORDER BY rowid''', (group_id,))
    return tuple({'operation': operation, 'action': action, 'object': obj, 'result': json.loads(result)}
                 for operation, action, obj, result in rows)


def _record(conn, state, operation, action, obj, seen, result, *,
            ups=None, receipt=None, undo=None, sealed=None):
    group_id = state.package.group_id
    if ups is not None:
        conn.execute('UPDATE rework_groups SET ups = ? WHERE group_id = ?', (json_text(ups), group_id))
    if receipt is not None:
        conn.execute('''INSERT INTO rework_receipts(receipt_id, group_id, ticket_id, operation, active, receipt)
                        VALUES (?, ?, ?, ?, 1, ?)''',
                     (receipt.receipt_id, group_id, receipt.ticket_id, operation, encode_receipt(receipt)))
    if undo is not None:
        conn.execute('UPDATE rework_receipts SET active = 0 WHERE group_id = ? AND receipt_id = ?',
                     (group_id, undo))
    if sealed is not None:
        conn.execute('INSERT INTO rework_seals(seal_id, group_id, sealed) VALUES (?, ?, ?)',
                     (sealed.seal_id, group_id, encode_seal(sealed)))
        conn.execute('UPDATE rework_groups SET seal_id = ? WHERE group_id = ?', (sealed.seal_id, group_id))
    conn.execute('UPDATE rework_groups SET seen = seen + 1 WHERE group_id = ?', (group_id,))
    conn.execute('''INSERT INTO rework_operations(group_id, operation, action, object, seen, result)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                 (group_id, operation, action, obj, seen, json_text(result)))


def _apply(conn, state, operation, action, obj, seen):
    package = state.package
    if action == 'flip':
        if obj not in package.piece_map():
            raise ActionRejected(state, '该片不在返缝组中')
        block = next(members for members in state.blocks() if obj in members)
        ups = dict(state.ups)
        for piece_id in block:
            ups[piece_id] = 'back' if ups[piece_id] == 'front' else 'front'
        result = {'action': 'flip', 'piece_id': obj, 'block': block}
        _record(conn, state, operation, action, obj, seen, result, ups=ups)
        return result
    if action == 'sew':
        ticket = package.ticket_map().get(obj)
        if ticket is None:
            raise ActionRejected(state, '原单不属于本返缝组')
        if any(receipt.ticket_id == obj for receipt in state.active):
            raise ActionRejected(state, '该原单已有在件实缝')
        differs = state.ups[ticket.left.piece_id] != state.ups[ticket.right.piece_id]
        if differs != (face_value(ticket.face) == REVERSED):
            raise ActionRejected(state, '实际朝向与原单同反关系不合')
        receipt = make_receipt(package.group_id, ticket, operation)
        result = {'action': 'sew', 'ticket_id': obj, 'receipt_id': receipt.receipt_id}
        _record(conn, state, operation, action, obj, seen, result, receipt=receipt)
        return result
    if action == 'undo':
        row = conn.execute('SELECT active FROM rework_receipts WHERE group_id = ? AND receipt_id = ?',
                           (package.group_id, obj)).fetchone()
        if row is None:
            raise ActionRejected(state, '原执不在本返缝组中')
        if not row[0]:
            raise ActionRejected(state, '该原执已拆缝')
        result = {'action': 'undo', 'receipt_id': obj}
        _record(conn, state, operation, action, obj, seen, result, undo=obj)
        return result
    key = f'rework-seal/{package.group_id}/{operation}'.encode('utf-8')
    seal_id = 'S-' + sha256(key).hexdigest()[:32]
    pieces = tuple(SealPiece(piece.piece_id, piece.revision, state.ups[piece.piece_id])
                   for piece in package.pieces)
    active = tuple(SealActive(receipt.ticket_id, receipt.operation, receipt.receipt_id)
                   for receipt in sorted(state.active, key=lambda row: row.ticket_id))
    sealed = make_seal(package.group_id, seal_id, pieces, active)
    result = {'action': 'seal', 'seal_id': seal_id}
    _record(conn, state, operation, action, obj, seen, result, sealed=sealed)
    return result


def perform_action(conn, values):
    group_id = identifier(values.get('group_id'), '组号')
    operation = identifier(values.get('operation'), '办理号')
    action = values.get('action')
    if action not in ACTIONS:
        raise Problem(400, '未知办理动作')
    seen = text(values.get('seen'), '状态标识', 200)
    obj = ''
    if action == 'flip':
        obj = identifier(values.get('piece_id'), '片号')
    elif action == 'sew':
        obj = identifier(values.get('ticket_id'), '原单号')
    elif action == 'undo':
        obj = identifier(values.get('receipt_id'), '原执号')
    with atomic(conn):
        state = read_state(conn, group_id)
        prior = conn.execute('''SELECT action, object, seen, result FROM rework_operations
                                WHERE group_id = ? AND operation = ?''', (group_id, operation)).fetchone()
        if prior is not None:
            if tuple(prior[:3]) == (action, obj, seen):
                return state, json.loads(prior[3]), True
            raise ActionRejected(state, '同号办理不得改参')
        if state.sealed:
            raise ActionRejected(state, '返缝组已封交，只能查阅或复领')
        if seen != state.seen:
            raise ActionRejected(state, '所见状态已过期，请按现况重办')
        result = _apply(conn, state, operation, action, obj, seen)
        return read_state(conn, group_id), result, False


def read_receipt(conn, group_id, receipt_id):
    state = read_state(conn, group_id)
    receipt_id = identifier(receipt_id, '原执号')
    row = conn.execute('SELECT receipt, active FROM rework_receipts WHERE group_id = ? AND receipt_id = ?',
                       (state.package.group_id, receipt_id)).fetchone()
    if row is None:
        raise Problem(404, '未知返缝原执')
    receipt = decode_receipt(row[0])
    ticket = state.package.ticket_map()[receipt.ticket_id]
    return receipt, bool(row[1]), ticket


def download_seal(conn, seal_id):
    row = conn.execute('SELECT sealed FROM rework_seals WHERE seal_id = ?',
                       (identifier(seal_id, '封交号'),)).fetchone()
    if row is None:
        raise Problem(404, '未知封交件')
    return row[0]
