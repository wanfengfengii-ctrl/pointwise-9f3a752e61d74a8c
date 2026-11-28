from issue.ledger import next_issuance_serial, read_issuance, save_issuance
from issue.packages import TicketPackage, encode_ticket
from issue.review import verify_review
from workbench import atomic, identifier


def issue_ticket(conn, confirmation):
    with atomic(conn):
        reviewed = verify_review(conn, confirmation)
        proof = reviewed.proof
        serial = next_issuance_serial(conn)
        ticket = TicketPackage(f'T{serial:06d}', f'I{serial:06d}', proof.show, proof.measure_revision,
                               proof.left, proof.right, proof.face, proof.evidence)
        save_issuance(conn, serial, reviewed.confirmation, ticket)
        return ticket


def download_ticket(conn, ticket_id):
    return encode_ticket(read_issuance(conn, identifier(ticket_id, '原单号')))
