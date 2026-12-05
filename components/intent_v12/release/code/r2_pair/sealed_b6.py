"""Data-only schema adapter for original sealed B6 deliveries to the R2 loader.

No consumer bind, evaluator, provider or optimizer is called. Original snapshot
and evaluation occurrence identities are preserved inside a new lineage envelope.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path, PurePosixPath
import zipfile
from va.common import ROOT, read, raw, sha, require, decode, exact
from .external_report import endpoint, evaluator_closure, ENDPOINT_RULE

VERSION = 'SEALED_B6_DATA_ONLY_V1'
ORIGIN = 'SEALED_B6_P0'
STATUS = 'R2_ON_CURRENT_MAPS_NOT_EXECUTED'


from va.receiver import original_text_digest

def safe_member(name):
    require(isinstance(name, str) and name and not PurePosixPath(name).is_absolute()
            and '..' not in PurePosixPath(name).parts and '\\' not in name and ':' not in name,
            'SEALED_B6_SAFE_MEMBER')
    return name


class SavedArchive:
    def __init__(self, path, digest):
        self.path = Path(path)
        require(sha(self.path.read_bytes()) == digest, 'SEALED_B6_ARCHIVE_HASH')
        self.digest = digest
        with zipfile.ZipFile(self.path) as z:
            names = z.namelist()
            require(len(names) == len(set(n.casefold() for n in names)), 'SEALED_B6_DUPLICATE_MEMBERS')
            for n in names:safe_member(n)
            require(z.testzip() is None, 'SEALED_B6_ARCHIVE_CRC')
            self.files = decode(z.read('MANIFEST.json'))['files']
            require(set(names) == set(self.files) | {'MANIFEST.json'}, 'SEALED_B6_MANIFEST_COVERAGE')
            for n, identity in self.files.items():
                b = z.read(n)
                require(identity['sha256'] == sha(b) and identity['bytes'] == len(b), 'SEALED_B6_MEMBER_HASH:'+n)

    def get(self, name):
        safe_member(name)
        with zipfile.ZipFile(self.path) as z:body = z.read(name)
        require(sha(body) == self.files[name]['sha256'], 'SEALED_B6_MEMBER_CHANGED')
        return decode(body)

    def resolve(self, subject, cell):
        """Resolve the actual producer layout through the authenticated manifest."""
        safe_member(subject);safe_member(cell)
        prefix = 'attempts/'+cell+'/' if any(n.startswith('attempts/'+cell+'/') for n in self.files) else 'cells/'+cell+'/'
        finals = [n for n in self.files if n.startswith(prefix) and n.endswith('/FINAL.json')]
        p0s = [n for n in self.files if n.startswith(prefix) and n.endswith('/P0.json')]
        require(len(finals) == len(p0s) == 1, 'SEALED_B6_UNIQUE_FINAL_AND_DELIVERY')
        delivery = p0s[0].rsplit('/', 1)[0]+'/'
        evidence = prefix+'inputs/'+subject+'/' if prefix.startswith('attempts/') else 'inputs/'+subject+'/'
        roles = dict(final=finals[0], p0=p0s[0], seal=delivery+'SEAL.json',
                     consumer=delivery+'consumer/RAW_RETURN.json', consumer_request=delivery+'consumer/REQUEST.json',
                     request=delivery+'evaluation/REQUEST.json', payload=delivery+'evaluation/RAW.json',
                     accepted=delivery+'evaluation/ACCEPTED.json', evidence=evidence+'EVIDENCE.json',
                     input_identity=evidence+'AUTHENTICATED.json')
        missing = [n for n in roles.values() if n not in self.files]
        require(not missing, 'MISSING_SAVED_BIND_OR_RECORD:'+','.join(missing))
        return roles


def descriptor_identity(path, item):
    path = Path(path)
    require(sha(path.read_bytes()) == item['descriptor_sha256'], 'SEALED_B6_DESCRIPTOR')
    manifest = path.parent/'manifest.json'
    require(sha(manifest.read_bytes()) == item['manifest_sha256'], 'SEALED_B6_DESCRIPTOR_MANIFEST')
    for n, identity in read(manifest)['members'].items():
        safe_member(n)
        b = (path.parent/n).read_bytes()
        require(sha(b) == identity['sha256'] and len(b) == identity['bytes'], 'SEALED_B6_DESCRIPTOR_MEMBER:'+n)
    d = read(path)
    require(d['preparation_id'] == item['input_id'] and d['subject_id'] == item['subject'], 'SEALED_B6_INPUT_ID')
    return d


def validate(records, descriptor, subject, *, closure=None):
    """Static identity/availability only; does not restore a graph or compute Q."""
    f,p0,seal,e,item = (records[k] for k in ('final','p0','seal','evidence','input_identity'))
    d = descriptor_identity(descriptor, item)
    require(item['subject'] == e['subject'] == subject and sha(raw(e)) == item['evidence_sha256']
            and e['descriptor_sha256'] == item['descriptor_sha256'] and e['input_id'] == item['input_id'], 'SEALED_B6_EVIDENCE')
    components = read(Path(descriptor).parent/d['roles']['components'])
    aliases = {f'T{i:0{max(4,len(str(len(components))))}d}': c['component_id']
               for i,c in enumerate(sorted(components,key=lambda c:c['component_id']),1)}
    entities = {c['component_id']: c['entity_ids'] for c in components}
    require(e['components'] == aliases and e['component_entities'] == {h:entities[c] for h,c in aliases.items()}, 'SEALED_B6_ALIAS_CANONICAL')
    require(set(f['owners']) == set(aliases), 'SEALED_B6_OWNER_AXIS')
    assignments = sorted((dict(entity_id=entity, service_id=f['owners'][h])
                          for h,c in aliases.items() for entity in entities[c]),key=lambda r:r['entity_id'])
    require(assignments == f['assignment'] == p0['assignments'], 'SEALED_B6_OWNER_EQUALITY')
    groups = sorted(sorted(h for h,s in f['owners'].items() if s == sid) for sid in set(f['owners'].values()))
    require(f['partition_sha256'] == p0['partition_sha256'] == sha(raw(groups)), 'SEALED_B6_PARTITION')
    ids = [r['id'] for r in f['catalog']]
    sizes = Counter(r['service_id'] for r in assignments)
    k = len(ids)
    require(ids == [f'S{i:02d}' for i in range(1,k+1)] and set(ids) == set(sizes)
            and k == f['K_occupied'] == f['score']['K'] and 3 <= k <= f['K_catalog'] <= 12,
            'SEALED_B6_OCCUPIED_K')
    require(all(e['constraints']['min_mass'] <= n <= e['constraints']['max_mass'] for n in sizes.values())
            and len(assignments) == item['N'], 'SEALED_B6_CAPACITY')
    require(p0['catalog'] == f['catalog'] and p0['origin'] == f['origin'] == 'QWEN_OCCUPIED_K_LITERAL_OWNERS'
            and p0['cell']['subject'] == subject and isinstance(p0['cell']['profile'], str), 'SEALED_B6_PRODUCER')
    captured = records['consumer'];bound = captured['bound'];receipt = captured['receipt']
    require(receipt['returncode'] == 0 and receipt['data_only'] is True
            and receipt['descriptor_sha256'] == item['descriptor_sha256']
            and receipt['output_sha256'] == sha(raw(bound)), 'SEALED_B6_CONSUMER_RECEIPT')
    require(seal['ownership_equality'] is True and seal['consumer_receipt'] == receipt
            and seal['raw_response_sha256'] == f['raw_response_sha256'], 'SEALED_B6_SEAL')
    snapshot = bound['snapshot'];inp = snapshot['input'];original = inp['original'];state = original['parent']
    cfg = original['context']['configuration']
    expected_cfg = deepcopy(read(Path(descriptor).parent/d['roles']['context'])['configuration'])
    expected_cfg.update(num_services=k,service_ids=ids)
    require(records['consumer_request'] == dict(configuration=cfg,assignment=assignments)
            and cfg == expected_cfg == bound['metric_view']['configuration'], 'SEALED_B6_CONFIGURATION')
    published = lambda role: read(Path(descriptor).parent/d['roles'][role])
    require(original['source_cards'] == published('cards'), 'SEALED_B6_SOURCE_CARDS')
    for actual, expected, excluded in (
        (original['context'], published('context'), {'configuration','context_id','evidence_sha256'}),
        (inp['weighted_graph'], published('weighted_graph'), {'configuration','old_context_id','old_evidence_sha256'}),
        (bound['metric_view'], published('metric_view'), {'configuration','binding','evaluation_view_id'})):
        require({n:v for n,v in actual.items() if n not in excluded} ==
                {n:v for n,v in expected.items() if n not in excluded}, 'SEALED_B6_PUBLISHED_GRAPH_BINDING')
    runtime_members = published('runtime_binding')['members']
    for name,digest in original['source_implementation'].items():
        safe_member(name)
        expected = runtime_members.get('steerdec/'+name)
        if expected is not None:
            require(digest == expected['sha256'], 'SEALED_B6_CONSUMER_CODE:'+name)
        else:
            require(name == 'v3_legacy_fingerprints.json' and
                    original_text_digest(ROOT/'consumer_runtime',name) == digest,
                    'SEALED_B6_CONSUMER_LEGACY_CLOSURE')
    require(state == p0['validated_state'] and state['assignments'] == assignments
            and state['preparation_id'] == item['input_id'], 'SEALED_B6_STATE')
    require(bound['schema'] == 'veriarch-java-b-cold-data-v1' and bound['project'] == subject
            and bound['origin'] == 'EXPLICIT_CALLER_ASSIGNMENT'
            and bound['used_budgets'] == dict(commits=0,movements=0,rounds=0,scans=0,starts=0)
            and not snapshot['own_records'] and snapshot['start']['inherited_movements'] == 0
            and snapshot['start']['inherited_recorded_attempts'] == 0, 'SEALED_B6_ZERO_INHERITED_R2')
    # The consumer has a separate import domain; the snapshot records its original
    # implementation, checked by the unchanged loader's legacy-aware restoration.
    from steerdec.v3_turbomq import fingerprint
    require(snapshot['start']['original_arm_binding']['input_hash'] == fingerprint(inp), 'SEALED_B6_SNAPSHOT_BINDING')
    require(records['request']['context']['binding']['parent'] == sha(raw(seal)), 'SEALED_B6_EVALUATION_PARENT')
    ev = dict(population=[r['entity_id'] for r in assignments], descriptor_sha256=item['descriptor_sha256'],
              evidence_id=item['exposure']['evidence_id'])
    external = endpoint(subject=subject, role='INITIAL', state=state, request=records['request'],
        payload=records['payload'], accepted=records['accepted'], evidence=ev,
        closure=evaluator_closure() if closure is None else closure, p0_origin=ORIGIN,
        terminal_status=STATUS, q_exact=snapshot['start']['parent_Q'])
    require(not external['contradictions'], 'SEALED_B6_EXTERNAL_SIZE_CONTRADICTION')
    return dict(status='READY_DATA_ONLY',subject=subject,N=len(assignments),K=k,state_id=state['state_id'],
                starting_Q_saved=snapshot['start']['parent_Q'],external=external,
                snapshot_sha256=sha(raw(snapshot)),configuration_sha256=sha(raw(cfg)),
                producer_profile=p0['cell']['profile'],producer_edition=p0['cell'].get('source_edition'))


def register(archive, digest, subject, cell, descriptor, output):
    saved = SavedArchive(archive, digest)
    roles = saved.resolve(subject,cell)
    records = {k:saved.get(n) for k,n in roles.items()}
    result = validate(records,descriptor,subject)
    provenance = dict(archive_path=str(Path(archive).resolve()),archive_sha256=digest,cell=cell,
        objects={k:dict(member=n,**saved.files[n]) for k,n in roles.items()},
        baseline_costs='Retained in original campaign/call/reservation records; never charged as R2')
    result['external']['sources'] = provenance
    value = dict(version=VERSION,origin=ORIGIN,subject=subject,descriptor=str(Path(descriptor).resolve()),
                 provenance=provenance,records=records,static_receipt=result,status=STATUS)
    exact(output,value)
    return result


def registration(path):
    reg = read(path)
    require(reg['version'] == VERSION and reg['origin'] == ORIGIN and reg['status'] == STATUS, 'SEALED_B6_REGISTRATION')
    # Exact member hashes protect copied originals even if their archive is offline.
    for name,obj in reg['provenance']['objects'].items():
        b = raw(reg['records'][name])
        require(sha(b) == obj['sha256'] and len(b) == obj['bytes'], 'SEALED_B6_REGISTERED_BYTES:'+name)
    receipt = validate(reg['records'],reg['descriptor'],reg['subject'])
    receipt['external']['sources'] = reg['provenance']
    require(receipt == reg['static_receipt'], 'SEALED_B6_REGISTRATION_RECEIPT')
    return reg


def prepare(registration_path, output):
    reg = registration(registration_path);records = reg['records'];p0 = records['p0']
    root = Path(output);require(not root.exists(), 'SEALED_B6_FRESH_SCRATCH_REQUIRED')
    subject = reg['subject'];bound = records['consumer']['bound'];snapshot = bound['snapshot']
    state = p0['validated_state'];cfg = snapshot['input']['original']['context']['configuration']
    k = reg['static_receipt']['K'];q = snapshot['start']['parent_Q']
    lineage = dict(reg['provenance'],original_P0_sha256=reg['provenance']['objects']['p0']['sha256'],
                   original_SEAL_sha256=reg['provenance']['objects']['seal']['sha256'])
    envelope = dict(origin=ORIGIN,project=subject,k=k,validated_state=state,validated_configuration=cfg,
                    catalog=p0['catalog'],lineage=lineage)
    envelope['record_hash'] = sha(raw(envelope))
    from steerdec.pilot_replication import FORMULA_PROFILE
    impl = {n:sha((ROOT/'steerdec'/n).read_bytes()) for n in ('postrun_evaluation.py','pilot_replication.py','pilot_contracts.py')}
    d = read(reg['descriptor']);view = deepcopy(bound['metric_view'])
    view['coverage'] = dict(enriched=view['coverage'])
    view.update(source_revision=d['scientific_binding'].get('commit'),source_binding=d['scientific_binding'],
                formula_profile=FORMULA_PROFILE,implementation=impl)
    data = root/'pair_data'
    exact(data/'P0.jsonl',envelope);exact(data/'SEALED_B6_REGISTRATION.json',reg)
    exact(data/'METRICS.jsonl',dict(project=subject,role='B4',status='VALID',state=state,configuration=cfg,
          Q=dict(exact=q),observation=None,origin='IMPORTED_SEALED_B6_P0_Q_ONLY'))
    exact(data/'EXTERNAL_P0.json',records['payload'])
    exact(data/'OBSERVATION_RECEIPT.json',dict(origin=ORIGIN,legacy_scoring=False,
          original_acceptance=records['accepted'],lineage=lineage))
    exact(data/'BOUNDARY_SIDECAR.json',dict(projects={subject:dict(status='NOT_APPLICABLE',reason='Data-only saved import')}))
    member='pair_data/SEALED_B6_ARM.json'
    exact(root/member,dict(bound,arm='B4',metric_view=view))
    inp=snapshot['input']
    row=dict(project=subject,arm='B4',arm_id=subject+'--'+ORIGIN,member=member,sha256=sha((root/member).read_bytes()),k=k,
        state_id=state['state_id'],record_hash=envelope['record_hash'],
        graph_payload_sha256=sha(raw({n:v for n,v in inp['weighted_graph'].items() if n not in ('configuration','old_evidence_sha256')})),
        directed_sha256=sha(raw({n:view[n] for n in ('calls','coverage','source_revision','source_binding','formula_profile','implementation')})),
        source_cards_sha256=sha(raw(inp['original']['source_cards'])))
    from va.budgeted_history import VIEW
    m=deepcopy(read(ROOT/'pair_data/CAMPAIGN.json'))
    m.update(campaign=subject+'--sealed-b6-data-only',comparison_role=ORIGIN,arms=[row],project_order=[subject],
        descriptor_input_id=d['preparation_id'],maintenance_stage_only=True,default_enabled=False,
        data_only_adapter=VERSION,r2_execution_authority=None,R2_status=STATUS,maximum_new_project_starts=45,
        run_spec=dict(P0_origin=ORIGIN,P0_sha256=sha(raw(envelope)),view=VIEW,history_policy=VIEW,
                      endpoint_rule=ENDPOINT_RULE,dispatch_authorized=False),
        p0_sha256=sha((data/'P0.jsonl').read_bytes()),initial_metrics_sha256=sha((data/'METRICS.jsonl').read_bytes()),
        observation_receipt_sha256=sha((data/'OBSERVATION_RECEIPT.json').read_bytes()),
        boundary_sidecar_sha256=sha((data/'BOUNDARY_SIDECAR.json').read_bytes()),
        sealed_registration_sha256=sha((data/'SEALED_B6_REGISTRATION.json').read_bytes()))
    cap=max(220,41*(k-1));m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap)
    m['effective_profile']['candidate_rows']=cap
    for field in ('engine_sources','maintenance_sources','b6_sources'):
        m[field]={n:sha((ROOT/n).read_bytes()) for n in m[field]}
    for package in ('va','r2_pair'):
        m['maintenance_sources'].update({p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in (ROOT/package).glob('*.py')})
    exact(data/'R2_SETTINGS.json',read(ROOT/'pair_data/R2_SETTINGS.json'));exact(data/'CAMPAIGN.json',m)
    external = reg['static_receipt']['external']
    from .external_report import table, LEGACY
    exact(data/'EXTERNAL_ENDPOINTS.json',dict(rows=[external],legacy=LEGACY))
    (data/'EXTERNAL_ENDPOINTS.csv').write_bytes(table([external]))
    return m,root


def qualify(prepared):
    """One saved state through the existing loader and fresh-state initializer."""
    from .loader import campaign,load_arm
    from steerdec.verifier_refinement import fresh_state
    root=Path(prepared);m=campaign(root,code_source=ROOT)
    require(m.get('data_only_adapter') == VERSION, 'SEALED_B6_DATA_ONLY_MANIFEST')
    bundle,receipt=load_arm(m,m['arms'][0],root,data_only=True)
    cold=fresh_state(bundle);project=cold['projects'][m['project_order'][0]]
    require(project['status'] != 'START_BLOCKED' and all(project[k] == 0 for k in
        ('edits','new_starts','fresh_scans','commits','inherited_movements','inherited_attempts','inherited_history_events','inherited_revisions'))
        and not project['rounds'] and not project['assessments'] and not cold['tables'], 'SEALED_B6_FRESH_STATE')
    reg=registration(root/'pair_data/SEALED_B6_REGISTRATION.json')
    receipt.update(status='PASS_DATA_ONLY',R2_status=STATUS,provider_creations=0,generations=0,
                   optimizer_scans=0,consumer_binds=0,full_evaluations=0,
                   registration_sha256=m['sealed_registration_sha256'],fresh_state_sha256=sha(raw(cold)),
                   prepared_manifest_sha256=sha((root/'pair_data/CAMPAIGN.json').read_bytes()),
                   maintenance_edition=sha(raw(read(ROOT/'b6_q25_rc1/EDITION.json'))),
                   original_external_evaluation_id=reg['records']['payload']['evaluation_id'],
                   descriptor_sha256=reg['records']['input_identity']['descriptor_sha256'],
                   evidence_id=reg['records']['input_identity']['exposure']['evidence_id'],
                   original_objects=reg['provenance']['objects'])
    exact(root/'DATA_ONLY_RECEIPT.json',receipt)
    return receipt
