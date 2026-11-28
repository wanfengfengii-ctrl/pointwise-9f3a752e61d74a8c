from dataclasses import dataclass

from exhibit.intake import ReceivedReceipt, list_received_receipts
from exhibit.requirements import RequiredSeam, list_required_seams, seam_key


@dataclass(frozen=True)
class SeamCoverage:
    required: tuple[RequiredSeam, ...]
    missing: tuple[RequiredSeam, ...]
    matched: tuple[tuple[RequiredSeam, ReceivedReceipt], ...]

    @property
    def ready(self):
        return bool(self.required) and not self.missing

    def data(self):
        return {'required': [seam.key for seam in self.required], 'missing': [seam.key for seam in self.missing],
                'matched': [{'seam': seam.key, 'receipt_id': received.receipt.receipt_id}
                            for seam, received in self.matched], 'ready': self.ready}


def calculate_coverage(conn, show):
    required = list_required_seams(conn, show)
    earliest = {}
    for received in list_received_receipts(conn, show):
        receipt = received.receipt
        earliest.setdefault(seam_key(receipt.left, receipt.right), received)
    missing = tuple(seam for seam in required if seam.key not in earliest)
    matched = tuple((seam, earliest[seam.key]) for seam in required if seam.key in earliest)
    return SeamCoverage(required, missing, matched)
