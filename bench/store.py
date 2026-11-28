from bench.receipts import decode_receipt, encode_receipt
from issue.packages import decode_ticket, encode_ticket
from workbench import atomic, database


def open_bench_store(path):
    return database(path)


def init_bench_store(conn):
    with atomic(conn):
        conn.execute('''CREATE TABLE IF NOT EXISTS loaded_tickets (
            ticket_id TEXT PRIMARY KEY,
            package TEXT NOT NULL
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS stitch_results (
            ticket_id TEXT PRIMARY KEY REFERENCES loaded_tickets(ticket_id),
            receipt_id TEXT UNIQUE NOT NULL,
            operation TEXT NOT NULL,
            receipt TEXT NOT NULL
        )''')


def save_loaded_ticket(conn, ticket):
    conn.execute('INSERT INTO loaded_tickets(ticket_id, package) VALUES (?, ?)',
                 (ticket.ticket_id, encode_ticket(ticket)))


def find_loaded_ticket(conn, ticket_id):
    row = conn.execute('SELECT package FROM loaded_tickets WHERE ticket_id = ?', (ticket_id,)).fetchone()
    return decode_ticket(row[0]) if row else None


def list_loaded_tickets(conn):
    return tuple(ticket_id for (ticket_id,) in conn.execute('SELECT ticket_id FROM loaded_tickets ORDER BY ticket_id'))


def save_stitch_result(conn, receipt):
    conn.execute('''INSERT INTO stitch_results(ticket_id, receipt_id, operation, receipt)
                    VALUES (?, ?, ?, ?)''',
                 (receipt.ticket_id, receipt.receipt_id, receipt.operation, encode_receipt(receipt)))


def find_stitch_result(conn, ticket_id):
    row = conn.execute('SELECT receipt FROM stitch_results WHERE ticket_id = ?', (ticket_id,)).fetchone()
    return decode_receipt(row[0]) if row else None
