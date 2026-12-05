"""Generic capability instructions. Existing schemas/bounds and correction remain."""
from experiments.count_first.prompts import SYSTEM as ORIGINAL_SYSTEM

SHARED = '''The facts separate operation/signature/domain-reference observations from
implementation mechanisms. All listed method names are cached direct members of
the bound owner; optional signatures and annotations may be a bounded subset.
Names and annotations do not prove full behavior, runtime activation, data
ownership or deployment independence. Missing/omitted evidence is not absence.

Related responsibilities may cross controller, service, repository and entity
mechanisms. Common framework signatures, packages, inheritance or dependencies
alone do not establish a shared service. Read the whole owner's operation
inventory rather than only the first listed signatures.

Tooling, bootstrap, probes, implementation variants and cross-cutting helpers all
need one owner. An evidenced operational capability can justify a service;
technical-layer similarity alone cannot. Neither one residual group nor a service
for every helper is required. An implementation family is not proof of mutually
exclusive deployments. A multi-responsibility component remains indivisible:
choose a provisional ownership compromise, without splitting, duplicating or
hiding it. Mechanical legality is not semantic certification.'''
SYSTEM = ORIGINAL_SYSTEM + '\n\n' + SHARED
CATALOG_TASK = '''Propose ONE provisional evidence-supported service catalog, S=3..9.
Infer responsibilities first from operations and the concepts/types they manipulate
across the full component universe and original hard occupancy/atomicity rules.
Do not derive S from packages, technical layers, storage backends or graph clusters.
Do not always choose the smallest/largest count, equal-size services or a metric band.
Consider whether a nearby merge would conflate distinct supported responsibilities
or a nearby split would make a thin implementation-only service. These are design
comparisons within one response, not alternative mappings, metric estimates,
additional calls or an optimality proof.

Return only {"services":[{"service_id":"...","responsibility":"...","examples":["..."]}],"uncertainty":"..."}.
Use a distinct lowercase service_id (maximum 48 characters), one brief responsibility
sentence (maximum 240) distinguishing scope/main operations/concepts, and one to
three original readable component keys as advisory examples, never must-links.
Use the existing uncertainty field (maximum 600 characters) for the principal
merge/split trade-off and material atomicity/evidence limitations. No role table,
ownership notes, confidence numbers, repeated count, extra fields, hidden reasoning
trace or predicted scores. S is list length; 3..9 is scope, not true-count proof.
Supported narrow input_issue remains available only for a concrete input defect.'''
B_TASK = '''Given the accepted catalog, return only {"assignment":{<every original
component key>:<one accepted service ID>}}. Use all operation coverage, exact
concept/type references, mechanism facts and static dependencies together to
choose owners under the provisional responsibilities. Common mechanisms do not
force common owners; cross-layer groupings are permitted. Read the complete
method-name inventory for broad coordinators/facades.

S/catalog are fixed. Every original atomic component must have exactly one owner;
all components are eligible for any catalog owner. No frozen core, boundary-only
mask, host-supplied partition or automatic leftover placement exists. Preserve
entity masses, original co-location/separation rules, nonempty services and the
actual occupancy bounds. Do not split classes, change S, invent catch-all owners
outside the catalog or target a metric band. Advisory examples are not ownership
locks. No repeated membership lists or ownership explanations.'''


def prompt(plan, stage, *, catalog=None, repair=None, transaction=None):
    from experiments.single_map_patch.contract import frozen, require, raw
    from experiments.single_map_patch.prompts import DELTA_TASK, FULL_TASK
    from .evidence import verify, render
    value=verify(plan)
    if stage=='A':task=CATALOG_TASK
    else:
        frozen(catalog);require(stage in ('B','DELTA'),'V2_STAGE')
        task=B_TASK if stage=='B' else DELTA_TASK
        task+='\nACCEPTED_CATALOG:\n'+raw(catalog['response']).decode()
    if stage=='DELTA':
        require(transaction is not None,'DELTA_TRANSACTION_REQUIRED')
        task+='\nCOMPLETE_BASE_ASSIGNMENT:\n'+raw(transaction['base_mapping']).decode()
        task+='\nLITERAL_LOAD_VIEW (no proposed destinations):\n'+raw(transaction['validation']['load_view']).decode()
        task+='\nMECHANICAL_ERRORS:\n'+raw(transaction['validation']['feedback']).decode()
    task+='\nCAPABILITY_EVIDENCE_BEGIN\n'+render(value['view'])+'CAPABILITY_EVIDENCE_END'
    task+='\nNARROW_INPUT_ISSUE: {"input_issue":{"code":"IDENTITY_ERROR|MISSING_ESSENTIAL_INPUT|CONSTRAINT_CONFLICT|NO_FEASIBLE_PARTITION","detail":"specific witness, at most 600 characters"}}. Choose one code, not the pipe-separated string. Ordinary uncertainty is not an input defect.'
    if repair:
        task+='\nONE MECHANICAL CORRECTION. No further retry follows.'
        if stage=='B':task+='\n'+FULL_TASK
        task+='\nMECHANICAL_ERRORS:\n'+raw(repair['validation'].get('feedback',repair['validation'])).decode()
        task+='\nPREVIOUS_RESPONSE_BEGIN\n'+repair['original_response']+'\nPREVIOUS_RESPONSE_END'
    task+='\nEvidence version '+value['version']+'; rendered view identity '+value['view_identity']+'.'
    return task
