from dataclasses import dataclass

from measure.orientation import face_value
from measure.proofs import SeamProof, preview_seam
from measure.revisions import current_measure_revision
from pieces.catalog import PieceRef
from workbench import Problem, identifier, positive


@dataclass(frozen=True)
class ReviewConfirmation:
    show: str
    measure_revision: int
    left: PieceRef
    right: PieceRef
    left_revision: int
    right_revision: int
    face: str

    @classmethod
    def from_form(cls, values):
        face = values.get('face')
        face_value(face)
        return cls(identifier(values.get('show'), '展样号'),
                   positive(values.get('measure_revision'), '校样修订'),
                   PieceRef.parse(values.get('left')), PieceRef.parse(values.get('right')),
                   positive(values.get('left_revision'), '起始片修订'),
                   positive(values.get('right_revision'), '结束片修订'), face)

    def fields(self):
        return {'show': self.show, 'measure_revision': self.measure_revision,
                'left': self.left.token, 'right': self.right.token,
                'left_revision': self.left_revision, 'right_revision': self.right_revision, 'face': self.face}


@dataclass(frozen=True)
class ReviewedSeam:
    confirmation: ReviewConfirmation
    proof: SeamProof


def make_review_confirmation(proof):
    if proof.face is None or proof.measure_revision is None:
        raise Problem(409, '欠据或矛盾的校样不能确认')
    return ReviewConfirmation(proof.show, proof.measure_revision,
                              PieceRef(proof.left.show, proof.left.piece_id),
                              PieceRef(proof.right.show, proof.right.piece_id),
                              proof.left.revision, proof.right.revision, proof.face)


def verify_review(conn, confirmation):
    active = current_measure_revision(conn, confirmation.show)
    if active is None or active.revision != confirmation.measure_revision:
        raise Problem(409, '所见校样已过期，请重新预览')
    proof = preview_seam(conn, confirmation.show, confirmation.left, confirmation.right, active.revision)
    if proof.face is None:
        raise Problem(409, '当前校样欠据或矛盾，不能发行', proof_status=proof.result.status)
    if make_review_confirmation(proof) != confirmation:
        raise Problem(409, '所见片修订或缝面已变，请重新预览')
    return ReviewedSeam(confirmation, proof)
