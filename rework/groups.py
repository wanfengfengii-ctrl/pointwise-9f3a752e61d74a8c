from exhibit.requirements import list_required_seams, seam_key
from issue.ledger import read_issuance
from rework.packages import GroupPackage, ReworkRequirement, decode_group, encode_group, up_value
from workbench import Problem, atomic, identifier


def init_rework_groups(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS rework_groups (
        serial INTEGER PRIMARY KEY,
        group_id TEXT UNIQUE NOT NULL,
        show TEXT NOT NULL,
        package TEXT NOT NULL
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS rework_groups_by_show ON rework_groups(show, serial)')


def open_group(conn, show, ticket_ids, piece_id, up):
    show = identifier(show, '展样号')
    piece_id = identifier(piece_id, '片号')
    up = up_value(up)
    with atomic(conn):
        required = list_required_seams(conn, show)
        if not required:
            raise Problem(409, '该展样尚未固定必展接缝工作单')
        needed = {seam.key for seam in required}
        tickets = []
        for ticket_id in ticket_ids:
            ticket = read_issuance(conn, ticket_id)
            if ticket.show != show:
                raise Problem(409, f'原单 {ticket.ticket_id} 错归：不属于本展样')
            pair = seam_key(ticket.left.piece_id, ticket.right.piece_id)
            if pair not in needed:
                raise Problem(409, f'原单 {ticket.ticket_id} 错归：接缝不在固定工作单')
            tickets.append((pair, ticket))
        pairs = [pair for pair, _ in tickets]
        if len(set(pairs)) != len(pairs):
            raise Problem(409, '同一接缝选了多张原单')
        chosen = set(pairs)
        missing = [f'{seam.left}–{seam.right}' for seam in required if seam.key not in chosen]
        if missing:
            raise Problem(409, f'缺少必展原单：{"、".join(missing)}')
        endpoints = {}
        for _, ticket in tickets:
            for end in (ticket.left, ticket.right):
                prior = endpoints.setdefault(end.piece_id, end)
                if prior != end:
                    raise Problem(409, f'布片 {end.piece_id} 在各原单中的片修订相冲突')
        if piece_id not in endpoints:
            raise Problem(409, '指定朝上面的片不在组件布片中')
        pieces = tuple(endpoints[piece] for piece in sorted(endpoints))
        ordered = tuple(ticket for _, ticket in sorted(tickets, key=lambda row: row[1].ticket_id))
        serial = conn.execute('SELECT COALESCE(MAX(serial), 0) + 1 FROM rework_groups').fetchone()[0]
        package = GroupPackage(f'G{serial:06d}', show, ReworkRequirement(piece_id, up), pieces, ordered)
        conn.execute('INSERT INTO rework_groups(serial, group_id, show, package) VALUES (?, ?, ?, ?)',
                     (serial, package.group_id, show, encode_group(package)))
        return package


def read_group(conn, group_id):
    row = conn.execute('SELECT package FROM rework_groups WHERE group_id = ?',
                       (identifier(group_id, '组号'),)).fetchone()
    if row is None:
        raise Problem(404, '未知返缝组')
    return decode_group(row[0])


def list_show_groups(conn, show):
    rows = conn.execute('SELECT package FROM rework_groups WHERE show = ? ORDER BY serial', (show,))
    return tuple(decode_group(package) for (package,) in rows)
