from issue.packages import decode_ticket, encode_ticket
from workbench import Problem, json_text


def init_issue_ledger(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS issuances (
        serial INTEGER PRIMARY KEY,
        ticket_id TEXT UNIQUE NOT NULL,
        issuance TEXT UNIQUE NOT NULL,
        show TEXT NOT NULL,
        confirmation TEXT NOT NULL,
        package TEXT NOT NULL
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS issuances_by_show ON issuances(show, serial)')


def next_issuance_serial(conn):
    return conn.execute('SELECT COALESCE(MAX(serial), 0) + 1 FROM issuances').fetchone()[0]


def save_issuance(conn, serial, confirmation, ticket):
    conn.execute('''INSERT INTO issuances(serial, ticket_id, issuance, show, confirmation, package)
                    VALUES (?, ?, ?, ?, ?, ?)''',
                 (serial, ticket.ticket_id, ticket.issuance, ticket.show,
                  json_text(confirmation.fields()), encode_ticket(ticket)))


def read_issuance(conn, ticket_id):
    row = conn.execute('SELECT package FROM issuances WHERE ticket_id = ?', (ticket_id,)).fetchone()
    if row is None:
        raise Problem(404, '未知原试缝单')
    return decode_ticket(row[0])


def list_issuances(conn, show):
    rows = conn.execute('SELECT package FROM issuances WHERE show = ? ORDER BY serial', (show,))
    return tuple(decode_ticket(package) for (package,) in rows)
