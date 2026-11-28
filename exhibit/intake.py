from dataclasses import dataclass

from bench.receipts import BenchReceipt, decode_receipt, encode_receipt
from issue.ledger import read_issuance
from workbench import Problem, atomic


@dataclass(frozen=True)
class ReceivedReceipt:
    sequence: int
    receipt: BenchReceipt

    def data(self):
        return {'sequence': self.sequence, 'receipt': self.receipt.data()}


def init_intake(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS received_receipts (
        sequence INTEGER PRIMARY KEY,
        receipt_id TEXT UNIQUE NOT NULL,
        ticket_id TEXT UNIQUE NOT NULL REFERENCES issuances(ticket_id),
        show TEXT NOT NULL,
        receipt TEXT NOT NULL
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS receipts_by_show ON received_receipts(show, sequence)')


def _verify_against_issue(conn, receipt):
    try:
        ticket = read_issuance(conn, receipt.ticket_id)
    except Problem as error:
        if error.status != 404:
            raise
        raise Problem(409, '回件原单未在教师台发行') from error
    expected = (ticket.show, ticket.issuance, ticket.left.piece_id, ticket.right.piece_id,
                ticket.left.revision, ticket.right.revision, ticket.face)
    actual = (receipt.show, receipt.issuance, receipt.left, receipt.right,
              receipt.left_revision, receipt.right_revision, receipt.face)
    if actual != expected:
        raise Problem(409, '原执与冻结发行的展样、片对、修订或缝面不符')


def receive_receipt(conn, show, raw):
    receipt = decode_receipt(raw)
    if receipt.show != show:
        raise Problem(409, '原执不属于当前点收展样')
    with atomic(conn):
        _verify_against_issue(conn, receipt)
        rows = conn.execute('''SELECT sequence, receipt FROM received_receipts
                               WHERE receipt_id = ? OR ticket_id = ?''',
                            (receipt.receipt_id, receipt.ticket_id)).fetchall()
        if rows:
            sequence, prior = rows[0]
            if len(rows) == 1 and decode_receipt(prior) == receipt:
                return ReceivedReceipt(sequence, receipt)
            raise Problem(409, '原执号或原单已有不同回件')
        cursor = conn.execute('''INSERT INTO received_receipts(receipt_id, ticket_id, show, receipt)
                                 VALUES (?, ?, ?, ?)''',
                              (receipt.receipt_id, receipt.ticket_id, show, encode_receipt(receipt)))
        return ReceivedReceipt(cursor.lastrowid, receipt)


def list_received_receipts(conn, show):
    rows = conn.execute('''SELECT sequence, receipt FROM received_receipts
                           WHERE show = ? ORDER BY sequence''', (show,))
    return tuple(ReceivedReceipt(sequence, decode_receipt(raw)) for sequence, raw in rows)


def read_received_receipt(conn, receipt_id):
    row = conn.execute('SELECT sequence, receipt FROM received_receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
    if row is None:
        raise Problem(404, '未知已收原执')
    return ReceivedReceipt(row[0], decode_receipt(row[1]))
