from dataclasses import asdict, dataclass

from measure.observations import Observation
from measure.orientation import SAME, face_value
from pieces.revisions import PieceRevision
from workbench import Problem, identifier, json_object, json_text, object_fields, positive


@dataclass(frozen=True)
class TicketPackage:
    ticket_id: str
    issuance: str
    show: str
    measure_revision: int
    left: PieceRevision
    right: PieceRevision
    face: str
    evidence: tuple[Observation, ...]

    def data(self):
        return {'kind': 'quilt-ticket', 'version': 1, **asdict(self)}


def encode_ticket(ticket):
    return json_text(ticket.data()) + '\n'


def _check_lineage(ticket):
    if (ticket.left.show != ticket.show or ticket.right.show != ticket.show
            or ticket.left.piece_id == ticket.right.piece_id or ticket.left.revision == ticket.right.revision):
        raise Problem(400, '原单片对或片修订与展样不符')
    at = ticket.left.piece_id
    visited = {at}
    used = set()
    relation = SAME
    for edge in ticket.evidence:
        if edge.show != ticket.show or edge.number in used:
            raise Problem(400, '原单量测出处重复或不属本展样')
        if edge.left == at:
            at = edge.right
        elif edge.right == at:
            at = edge.left
        else:
            raise Problem(400, '原单量测出处未连成指定片对')
        if at in visited:
            raise Problem(400, '原单量测出处重复经过同一片')
        visited.add(at)
        used.add(edge.number)
        relation ^= face_value(edge.face)
    if at != ticket.right.piece_id or relation != face_value(ticket.face):
        raise Problem(400, '原单量测出处与裁定缝面不符')


def decode_ticket(raw):
    data = object_fields(json_object(raw), 'kind', 'version', 'ticket_id', 'issuance', 'show',
                         'measure_revision', 'left', 'right', 'face', 'evidence')
    if data['kind'] != 'quilt-ticket' or type(data['version']) is not int or data['version'] != 1:
        raise Problem(400, '试缝单文件类型或版本不符')
    if not isinstance(data['evidence'], list) or not data['evidence']:
        raise Problem(400, '原单须有完整量测出处')
    ticket = TicketPackage(identifier(data['ticket_id'], '原单号'), identifier(data['issuance'], '发行号'),
                           identifier(data['show'], '展样号'), positive(data['measure_revision'], '校样修订'),
                           PieceRevision.from_data(data['left']), PieceRevision.from_data(data['right']),
                           data['face'], tuple(Observation.from_data(row) for row in data['evidence']))
    _check_lineage(ticket)
    return ticket
