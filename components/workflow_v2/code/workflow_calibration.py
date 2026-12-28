"""Read the selected calibration once. Accounting consumes these checked bytes."""
from dataclasses import dataclass
import json
from pathlib import Path

from global_k54.common import read, require, sha, unique

REFERENCE = 'tokenizer/TOKENIZER_REFERENCE.json'


def verify_binding(binding, code):
    """The input paths may relocate, but every logical member is release-bound."""
    require(binding['reference_sha256'] == code[REFERENCE] and binding['requests'],
            'TOKENIZER_REFERENCE_BINDING')
    for name, value in binding['requests'].items():
        require(Path(name).name == name and name not in ('', '.', '..') and '\\' not in name
                and value == code['tokenizer/' + name], 'TOKENIZER_REQUEST_BINDING:' + name)


@dataclass(frozen=True)
class Calibration:
    reference: bytes
    evidence: dict

    @property
    def binding(self):
        return dict(reference_sha256=sha(self.reference),
                    requests={name: sha(data) for name, data in self.evidence.items()})

    def accounting(self, tokenizer):
        from steerdec.medium_capacity import Accounting
        result = Accounting(tokenizer, json.loads(self.reference, object_pairs_hook=unique), self.evidence)
        require(result.verified and result.calibrations, 'TOKENIZER_EQUIVALENCE_UNRESOLVED')
        result.workflow_binding = self.binding
        return result


def load(directory, release=None):
    release = Path(release) if release is not None else Path(__file__).resolve().parents[1]
    files = read(release/'metadata/RELEASE_IDENTITIES.json')['files']
    code = {name[5:]: value for name, value in files.items() if name.startswith('code/tokenizer/')}
    from release_view import calibration_data
    reference, evidence = calibration_data(directory, code)
    checked = Calibration(reference, evidence)
    verify_binding(checked.binding, code)
    return checked
