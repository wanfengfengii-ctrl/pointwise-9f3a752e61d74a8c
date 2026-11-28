import re
from dataclasses import dataclass
from hashlib import sha256

from rework.packages import up_value
from workbench import Problem, identifier, json_object, json_text, object_fields, positive


@dataclass(frozen=True)
class SealPiece:
    piece_id: str
    revision: int
    up: str

    @classmethod
    def from_data(cls, value):
        data = object_fields(value, 'piece_id', 'revision', 'up')
        return cls(identifier(data['piece_id'], '片号'), positive(data['revision'], '片修订号'),
                   up_value(data['up']))

    def data(self):
        return {'piece_id': self.piece_id, 'revision': self.revision, 'up': self.up}


@dataclass(frozen=True)
class SealActive:
    ticket_id: str
    operation: str
    receipt_id: str

    @classmethod
    def from_data(cls, value):
        data = object_fields(value, 'ticket_id', 'operation', 'receipt_id')
        return cls(identifier(data['ticket_id'], '原单号'), identifier(data['operation'], '办理号'),
                   identifier(data['receipt_id'], '原执号'))

    def data(self):
        return {'ticket_id': self.ticket_id, 'operation': self.operation, 'receipt_id': self.receipt_id}


@dataclass(frozen=True)
class SealedPackage:
    group_id: str
    seal_id: str
    pieces: tuple[SealPiece, ...]
    active: tuple[SealActive, ...]
    digest: str

    def basis(self):
        return {'group_id': self.group_id, 'seal_id': self.seal_id,
                'pieces': [piece.data() for piece in self.pieces],
                'active': [row.data() for row in self.active]}

    def data(self):
        return {'kind': 'quilt-rework-seal', 'version': 1, **self.basis(), 'digest': self.digest}


def seal_digest(basis):
    return sha256(json_text(basis).encode('utf-8')).hexdigest()


def make_seal(group_id, seal_id, pieces, active):
    draft = SealedPackage(group_id, seal_id, pieces, active, '')
    return SealedPackage(group_id, seal_id, pieces, active, seal_digest(draft.basis()))


def encode_seal(sealed):
    return json_text(sealed.data()) + '\n'


def decode_seal(raw):
    data = object_fields(json_object(raw), 'kind', 'version', 'group_id', 'seal_id', 'pieces', 'active', 'digest')
    if data['kind'] != 'quilt-rework-seal' or type(data['version']) is not int or data['version'] != 1:
        raise Problem(400, '封交件类型或版本不符')
    digest = data['digest']
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise Problem(400, '封交件核验摘要格式不符')
    if not isinstance(data['pieces'], list) or not data['pieces']:
        raise Problem(400, '封交件须含布片朝向')
    if not isinstance(data['active'], list):
        raise Problem(400, '封交件须含在件清单')
    pieces = tuple(SealPiece.from_data(row) for row in data['pieces'])
    piece_ids = [piece.piece_id for piece in pieces]
    if len(set(piece_ids)) != len(piece_ids):
        raise Problem(400, '封交件布片重复')
    active = tuple(SealActive.from_data(row) for row in data['active'])
    ticket_ids = [row.ticket_id for row in active]
    receipt_ids = [row.receipt_id for row in active]
    if len(set(ticket_ids)) != len(ticket_ids) or len(set(receipt_ids)) != len(receipt_ids):
        raise Problem(400, '封交件在件清单重复')
    return SealedPackage(identifier(data['group_id'], '组号'), identifier(data['seal_id'], '封交号'),
                         pieces, active, digest)
