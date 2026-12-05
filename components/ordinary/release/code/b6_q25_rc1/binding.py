"""Self-contained source and data bindings for the optional B6_Q25_RC1 profile."""
from pathlib import Path
import os
from va.common import raw, sha, read, require

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
BASE = Path(os.environ.get("STEERDEC_PROVIDER_DATA", str(SOURCE))).resolve()
SUBJECTS = ("jpetstore", "plants", "spring-petclinic", "daytrader", "acemair",
            "foodfrenzy", "ticket-monster", "personal-finance", "sismics-docs", "apache-roller")

def verify_code():
    edition = read(HERE/"EDITION.json")
    for name, digest in edition["source_files"].items():
        require(sha((SOURCE/name).read_bytes()) == digest, "SOURCE_DRIFT:"+name)
    require(sha((SOURCE.parent/'b6_q25_rc1.py').read_bytes()) == edition['entrypoint_sha256'], 'ENTRYPOINT_DRIFT')
    require(sha((BASE/"INPUTS.json").read_bytes()) == edition["input_binding_sha256"], "INPUT_BINDING_DRIFT")
    for name,digest in edition["data_files"].items():
        require(sha((BASE/name).read_bytes()) == digest, "DATA_DRIFT:"+name)
    require(read(HERE/"RUN_PLAN.json")["subjects"] == list(SUBJECTS), "RUN_PLAN_SUBJECTS")
    return dict(edition=sha(raw(edition)), files=len(edition["source_files"]))

def descriptor(subject):
    require(subject in SUBJECTS, "UNREGISTERED_SUBJECT")
    item = next(x for x in read(BASE/"INPUTS.json") if x["subject"] == subject)
    return BASE/item["descriptor"]

def authenticate_input(subject):
    if (HERE/"EDITION.json").exists():
        require(sha((BASE/"INPUTS.json").read_bytes()) == read(HERE/"EDITION.json")["input_binding_sha256"], "INPUT_BINDING_DRIFT")
    item = next(x for x in read(BASE/"INPUTS.json") if x["subject"] == subject)
    d = descriptor(subject)
    require(sha(d.read_bytes()) == item["descriptor_sha256"], "INPUT_DESCRIPTOR_DRIFT")
    require(sha((d.parent/"manifest.json").read_bytes()) == item["manifest_sha256"], "INPUT_MANIFEST_DRIFT")
    for n, v in read(d.parent/"manifest.json")["members"].items():
        p = d.parent/n
        require(p.resolve().is_relative_to(d.parent.resolve()), "INPUT_PATH_ESCAPE")
        b = p.read_bytes()
        require(len(b) == v["bytes"] and sha(b) == v["sha256"], "INPUT_MEMBER_DRIFT:"+n)
    e = read(BASE/f"prepared/{subject}/evidence.json")
    require(sha(raw(e)) == item["evidence_sha256"] and len(e["components"]) == item["N"], "INPUT_EVIDENCE_DRIFT")
    return e, item
