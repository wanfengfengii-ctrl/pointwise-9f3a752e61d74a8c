from bench.loading import read_loaded_ticket
from bench.receipts import encode_receipt, make_receipt
from bench.store import find_stitch_result, save_stitch_result
from measure.orientation import face_value
from workbench import Problem, atomic, identifier


def stitch_once(conn, ticket_id, operation, face):
    operation = identifier(operation, '办理号')
    face_value(face)
    with atomic(conn):
        ticket = read_loaded_ticket(conn, ticket_id)
        prior = find_stitch_result(conn, ticket.ticket_id)
        if prior is not None:
            if prior.operation == operation and prior.face == face:
                return prior
            raise Problem(409, '原单已实缝，须按原办理号和实际缝面重领')
        if face != ticket.face:
            raise Problem(409, '实际缝面与冻结原单不符')
        receipt = make_receipt(ticket, operation, face)
        save_stitch_result(conn, receipt)
        return receipt


def download_receipt(conn, ticket_id):
    ticket = read_loaded_ticket(conn, ticket_id)
    receipt = find_stitch_result(conn, ticket.ticket_id)
    if receipt is None:
        raise Problem(404, '原单尚无实缝原执')
    return encode_receipt(receipt)
