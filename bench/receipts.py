from dataclasses import asdict, dataclass
from hashlib import sha256

from measure.orientation import face_value
from workbench import Problem, identifier, json_object, json_text, object_fields, positive


@dataclass(frozen=True)
class BenchReceipt:
    receipt_id: str
    ticket_id: str
    issuance: str
    show: str
    operation: str
    left: str
    right: str
    left_revision: int
    right_revision: int
    face: str

    def data(self):
        return {'kind': 'quilt-receipt', 'version': 1, **asdict(self)}


def make_receipt(ticket, operation, face):
    key = f'{ticket.issuance}/{ticket.ticket_id}'.encode('ascii')
    receipt_id = 'R-' + sha256(key).hexdigest()[:32]
    return BenchReceipt(receipt_id, ticket.ticket_id, ticket.issuance, ticket.show, operation,
                        ticket.left.piece_id, ticket.right.piece_id, ticket.left.revision,
                        ticket.right.revision, face)


def encode_receipt(receipt):
    return json_text(receipt.data()) + '\n'


def decode_receipt(raw):
    data = object_fields(json_object(raw), 'kind', 'version', 'receipt_id', 'ticket_id', 'issuance',
                         'show', 'operation', 'left', 'right', 'left_revision', 'right_revision', 'face')
    if data['kind'] != 'quilt-receipt' or type(data['version']) is not int or data['version'] != 1:
        raise Problem(400, '原执文件类型或版本不符')
    left = identifier(data['left'], '起始片')
    right = identifier(data['right'], '结束片')
    left_revision = positive(data['left_revision'], '起始片修订')
    right_revision = positive(data['right_revision'], '结束片修订')
    if left == right or left_revision == right_revision:
        raise Problem(400, '原执须含不同的两片及修订')
    face_value(data['face'])
    return BenchReceipt(identifier(data['receipt_id'], '原执号'), identifier(data['ticket_id'], '原单号'),
                        identifier(data['issuance'], '发行号'), identifier(data['show'], '展样号'),
                        identifier(data['operation'], '办理号'), left, right, left_revision, right_revision, data['face'])
