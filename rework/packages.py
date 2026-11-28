from dataclasses import asdict, dataclass

from issue.packages import TicketPackage, decode_ticket
from pieces.revisions import PieceRevision
from workbench import Problem, identifier, json_object, json_text, object_fields

UP_NAMES = ('front', 'back')
UP_CHOICES = (('front', '正面朝上'), ('back', '反面朝上'))


def up_value(value):
    if value not in UP_NAMES:
        raise Problem(400, '朝上面须为 front（正面）或 back（反面）')
    return value


def up_label(value):
    return dict(UP_CHOICES)[up_value(value)]


@dataclass(frozen=True)
class ReworkRequirement:
    piece_id: str
    up: str

    @classmethod
    def from_data(cls, value):
        data = object_fields(value, 'piece_id', 'up')
        return cls(identifier(data['piece_id'], '片号'), up_value(data['up']))

    def data(self):
        return {'piece_id': self.piece_id, 'up': self.up}


@dataclass(frozen=True)
class GroupPackage:
    group_id: str
    show: str
    required: ReworkRequirement
    pieces: tuple[PieceRevision, ...]
    tickets: tuple[TicketPackage, ...]

    def data(self):
        return {'kind': 'quilt-rework-group', 'version': 1, 'group_id': self.group_id, 'show': self.show,
                'required': self.required.data(),
                'pieces': [asdict(piece) for piece in self.pieces],
                'tickets': [ticket.data() for ticket in self.tickets]}

    def piece_map(self):
        return {piece.piece_id: piece for piece in self.pieces}

    def ticket_map(self):
        return {ticket.ticket_id: ticket for ticket in self.tickets}


def encode_group(package):
    return json_text(package.data()) + '\n'


def decode_group(raw):
    data = object_fields(json_object(raw), 'kind', 'version', 'group_id', 'show', 'required', 'pieces', 'tickets')
    if data['kind'] != 'quilt-rework-group' or type(data['version']) is not int or data['version'] != 1:
        raise Problem(400, '组件文件类型或版本不符')
    show = identifier(data['show'], '展样号')
    required = ReworkRequirement.from_data(data['required'])
    if not isinstance(data['pieces'], list) or not data['pieces']:
        raise Problem(400, '组件须含布片清单')
    pieces = tuple(PieceRevision.from_data(row) for row in data['pieces'])
    piece_map = {}
    for piece in pieces:
        if piece.show != show:
            raise Problem(400, '组件布片不属于本展样')
        if piece.piece_id in piece_map:
            raise Problem(400, '组件布片重复')
        piece_map[piece.piece_id] = piece
    if not isinstance(data['tickets'], list) or not data['tickets']:
        raise Problem(400, '组件须含冻结原单')
    tickets = tuple(decode_ticket(json_text(row)) for row in data['tickets'])
    ticket_ids = set()
    pairs = set()
    endpoints = set()
    for ticket in tickets:
        if ticket.show != show:
            raise Problem(400, '组件原单不属于本展样')
        if ticket.ticket_id in ticket_ids:
            raise Problem(400, '组件原单重复')
        ticket_ids.add(ticket.ticket_id)
        pair = tuple(sorted((ticket.left.piece_id, ticket.right.piece_id)))
        if pair in pairs:
            raise Problem(400, '组件原单接缝重复')
        pairs.add(pair)
        for end in (ticket.left, ticket.right):
            known = piece_map.get(end.piece_id)
            if known is None or known != end:
                raise Problem(400, '组件原单端点与布片清单不符')
            endpoints.add(end.piece_id)
    if endpoints != set(piece_map):
        raise Problem(400, '组件布片须恰为所选原单的端点')
    if required.piece_id not in piece_map:
        raise Problem(400, '指定朝上面的片不在组件布片中')
    return GroupPackage(identifier(data['group_id'], '组号'), show, required, pieces, tickets)
