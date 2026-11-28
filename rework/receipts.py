from dataclasses import asdict, dataclass
from hashlib import sha256

from measure.orientation import face_value
from workbench import Problem, identifier, json_object, json_text, object_fields, positive


@dataclass(frozen=True)
class ReworkReceipt:
    receipt_id: str
    group_id: str
    operation: str
    ticket_id: str
    issuance: str
    show: str
    left: str
    right: str
    left_revision: int
    right_revision: int
    face: str

    def data(self):
        return {'kind': 'quilt-rework-receipt', 'version': 1, **asdict(self)}


def make_receipt(group_id, ticket, operation):
    key = f'rework/{group_id}/{operation}'.encode('utf-8')
    receipt_id = 'R-' + sha256(key).hexdigest()[:32]
    return ReworkReceipt(receipt_id, group_id, operation, ticket.ticket_id, ticket.issuance, ticket.show,
                         ticket.left.piece_id, ticket.right.piece_id, ticket.left.revision,
                         ticket.right.revision, ticket.face)


def encode_receipt(receipt):
    return json_text(receipt.data()) + '\n'


def decode_receipt(raw):
    data = object_fields(json_object(raw), 'kind', 'version', 'receipt_id', 'group_id', 'operation',
                         'ticket_id', 'issuance', 'show', 'left', 'right',
                         'left_revision', 'right_revision', 'face')
    if data['kind'] != 'quilt-rework-receipt' or type(data['version']) is not int or data['version'] != 1:
        raise Problem(400, '返缝原执文件类型或版本不符')
    left = identifier(data['left'], '起始片')
    right = identifier(data['right'], '结束片')
    if left == right:
        raise Problem(400, '返缝原执须含不同的两片')
    face_value(data['face'])
    return ReworkReceipt(identifier(data['receipt_id'], '原执号'), identifier(data['group_id'], '组号'),
                         identifier(data['operation'], '办理号'), identifier(data['ticket_id'], '原单号'),
                         identifier(data['issuance'], '发行号'), identifier(data['show'], '展样号'),
                         left, right, positive(data['left_revision'], '起始片修订'),
                         positive(data['right_revision'], '结束片修订'), data['face'])
