from bench.store import find_loaded_ticket, save_loaded_ticket
from issue.packages import decode_ticket
from workbench import Problem, atomic, identifier


def load_ticket(conn, raw):
    ticket = decode_ticket(raw)
    with atomic(conn):
        existing = find_loaded_ticket(conn, ticket.ticket_id)
        if existing is not None:
            if existing != ticket:
                raise Problem(409, '同号原试缝单已有不同内容')
            return existing
        save_loaded_ticket(conn, ticket)
        return ticket


def read_loaded_ticket(conn, ticket_id):
    ticket = find_loaded_ticket(conn, identifier(ticket_id, '原单号'))
    if ticket is None:
        raise Problem(404, '未知已装原单')
    return ticket
