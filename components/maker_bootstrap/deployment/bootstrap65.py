"""Restore source inputs and fixed provider code only; never open a report archive."""
from pathlib import Path
import argparse,json,hashlib,zipfile,shutil
def sha(b):return hashlib.sha256(b).hexdigest()
def save(p,x):p.write_text(json.dumps(x,sort_keys=True,indent=2)+'\n')
def setup(root,drive):
 root=Path(root);meta=root/'metadata';source=root/'code';data=root/'provider_data';inputs=root/'source_inputs';data.mkdir(exist_ok=True);inputs.mkdir(exist_ok=True)
 spec=json.loads((meta/'SOURCE_LOCATIONS.json').read_bytes());closure={};archives={};roots={};infrastructure=('tokenizer/','transport_phase/','v5_assets/','native/')
 allow_named={'b6_q25_rc1/MODEL_LOCK.json','b6_q25_rc1/Q25_RUNTIME_IDENTITY.json'}
 for item in spec['source_archives']:
  p=drive/item['relative_path'];body=p.read_bytes();assert sha(body)==item['sha256'];z=zipfile.ZipFile(p);assert z.testzip() is None
  prefix=item.get('code_prefix','');archives[item['relative_path']]=dict(bytes=len(body),sha256=sha(body),CRC='PASS')
  for n in z.namelist():
   full=prefix+n
   if n.endswith('/'):continue
   if full.startswith('workflow/source/'):
    rel=full.removeprefix('workflow/source/')
    if not (rel.endswith('.py') or rel.startswith(infrastructure) or rel in allow_named):continue
    if rel.startswith(('pair_data/','prepared/','global_k')):continue
    dest=source/rel;content=z.read(n)
   elif full.startswith('data/tokenizer/'):
    rel=full.removeprefix('data/');dest=data/rel;content=z.read(n)
   else:continue
   assert dest.resolve().is_relative_to(root.resolve());dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
   closure[str(dest.relative_to(root))]=dict(archive=item['relative_path'],member=n,sha256=sha(content),bytes=len(content))
  if 'data/INPUTS.json' in z.namelist():
   source_map=json.loads(z.read('data/INPUTS.json'))
   for expected in spec['source_descriptors']:
    subject=expected['subject_label_for_harness_only'];row=next(x for x in source_map if x['subject']==subject);name='data/'+row['descriptor'];content=z.read(name)
    assert sha(content)==expected['descriptor_sha256'];descriptor=json.loads(content);assert descriptor['baseline_required'] is True and descriptor['chosen_k'] is None
    assert descriptor['scientific_binding']==expected['scientific_source_binding'];parent=name.rsplit('/',1)[0]+'/'
    keep={'veriarch-input.json','manifest.json','facts.jsonl','native/components.json','native/source-index.json','model-evidence/index.json'}
    names=[nn for nn in z.namelist() if nn.startswith(parent) and (nn[len(parent):] in keep or nn[len(parent):].startswith('source/')) and not nn.endswith('/')]
    target=inputs/subject;target.mkdir(exist_ok=True)
    for nn in names:
     rel=nn[len(parent):];dest=target/rel;assert dest.resolve().is_relative_to(target.resolve());dest.parent.mkdir(parents=True,exist_ok=True);content=z.read(nn);dest.write_bytes(content)
     closure[str(dest.relative_to(root))]=dict(archive=item['relative_path'],member=nn,sha256=sha(content),bytes=len(content))
    manifest=json.loads((target/'manifest.json').read_bytes())['members']
    for dest in target.rglob('*'):
     if not dest.is_file() or dest.name=='manifest.json':continue
     rel=dest.relative_to(target).as_posix();entry=manifest[rel];b=dest.read_bytes();assert len(b)==entry['bytes'] and sha(b)==entry['sha256']
    roots[subject]=dict(descriptor=str(target/'veriarch-input.json'),descriptor_sha256=expected['descriptor_sha256'],source_file_count=sum(n.startswith(parent+'source/') for n in names),restored_members=len(names))
  z.close();print('TASK65_SOURCE_ARCHIVE_RESTORED',item['relative_path'],flush=True)
 assert len(roots)==10
 preimages=json.loads((meta/'HELPER_PREIMAGES.json').read_bytes())
 for n,v in preimages.items():
  if n.startswith(('b6_q25_rc1/','va/')):assert sha((source/n).read_bytes())==v['sha256'],('HELPER_PREIMAGE_CHANGED',n)
 order=json.loads((meta/'HARNESS_ORDER.json').read_bytes());runs=[]
 for pas,subjects in [('primary',order['primary']),('fresh_repeat',order['repeats'])]:
  for s in subjects:runs.append(dict(run_id=s+'__'+pas,subject_label_for_report=s,**roots[s],**{'pass':pas}))
 save(meta/'HARNESS.json',dict(runs=runs,labels_are_harness_only=True,no_known_K_or_membership=True))
 receipt=dict(status='SOURCE_ONLY_RESTORED',upstream_archives=archives,files=closure,source_inputs=roots,historical_report_archives_restored=0,prepared_experiment_inputs_restored=0,source_parser_cache_reused=True,native_consumer_executed=False,
  provider_code_note='Fixed code files and model/runtime/tokenizer infrastructure only; historical campaign JSON, plans, drafts and results excluded',code_hashes={p.relative_to(source).as_posix():sha(p.read_bytes()) for p in sorted(source.rglob('*.py'))})
 save(meta/'RESTORATION_RECEIPT.json',receipt);print('TASK65_SOURCE_ONLY_CLOSURE_READY',len(roots),len(closure),flush=True)
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--drive',type=Path,required=True);a=ap.parse_args();setup(a.root,a.drive)
