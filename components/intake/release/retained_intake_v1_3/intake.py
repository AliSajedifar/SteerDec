"""Isolated raw-checkout/prepared-input bridge; Baseline Maker science is unchanged."""
import argparse, hashlib, json, os, shutil, subprocess, sys, time, traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION='STEERDEC_SOURCE_INTAKE_V1_3_STATUS'
HERE=Path(__file__).resolve().parent
def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def raw(v): return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def digest(v): return hashlib.sha256(raw(v)).hexdigest()
def identity(p):
 p=Path(p);return dict(bytes=p.stat().st_size,sha256=hashlib.file_digest(p.open('rb'),'sha256').hexdigest())
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw(v)+b'\n')
def require(v,msg):
 if not v:raise ValueError(msg)
def now():return datetime.now(timezone.utc).isoformat()
def command(args,receipt,env=None,*,check=True):
 args=list(map(str,args));t=time.perf_counter();start=now()
 done=subprocess.run(args,capture_output=True,text=True,env=env)
 write(receipt,dict(command=args,started_UTC=start,ended_UTC=now(),wall_seconds=time.perf_counter()-t,returncode=done.returncode,stdout=done.stdout,stderr=done.stderr))
 print(Path(receipt).name,done.returncode,done.stdout[-2500:],done.stderr[-2500:],flush=True)
 if check:require(done.returncode==0,'COMMAND_FAILED:'+str(receipt))
 return done.stdout.strip() if check else done
def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()

def verify_assets(assets):
 require(identity(assets/'ASSET_MANIFEST.json')['sha256']=='e7aa1560c739965f0e24820a93605588495ccde903544aed0774587821d641c5','RAW_KIT_IDENTITY')
 for n,b in read(assets/'ASSET_MANIFEST.json').items():require(identity(assets/n)==b,'ASSET_DRIFT:'+n)
 for n,b in read(assets/'ADAPTER_PIN.json')['members'].items():require(identity(assets/'adapter'/n)==b,'ADAPTER_DRIFT:'+n)
 sys.path[:0]=[str(assets/'adapter/src'),str(assets/'p5/code')]
 from baseline_maker_v1.run import verify_frozen
 verify_frozen(assets/'p5/metadata/METHOD_CONFIG.json')

def authority(cfg,assets,out):
 meta=out/'intake';snap=read(meta/'subject-content-manifest.json');inv=read(meta/'source-inventory.json');m=read(meta/'compile-classpath.json');scope=read(out/'scope.json');jdt=read(out/'jdt-artifacts.json');jvm=read(out/'jvm.json')
 jar=assets/'parser-runtime/parser-real-project-analyzer-0.1.0-SNAPSHOT.jar'
 runtime=read(assets/'RUNTIME_MANIFEST_TEMPLATE.json');runtime['jar_path']=str(jar);write(out/'runtime-manifest.json',runtime)
 direct={}
 for k,v in cfg['direct_maven'].items():
  import re
  direct[re.sub(r'(?<!^)(?=[A-Z])','_',k).lower()]=v
 java=Path(jvm['java_home']);schema=assets/'contracts'/read(assets/'SCHEMA_CONTRACTS.json')['base_schema']['path'];native=out/'native-analysis'
 a=dict(status='SEALED_EXECUTABLE',execution_gate=dict(decision='ALLOW',blockers=[]),authority_id='generic-source-intake-'+digest(cfg)[:16],authority_classification='ENGINEERING_ONLY_NOT_SCIENTIFIC',authority_purpose='Fresh source-only intake for one authorized Baseline Maker smoke; no legacy decomposition or optimization.',subject_repository=dict(name=cfg['repository_key'],repository_key=cfg['repository_key'],canonical_identity=cfg['repository_key'],commit=snap['commit'],git_tree=snap['gitTree'],content_manifest=dict(file=str(meta/'subject-content-manifest.json'),semantic_hash=snap['contentManifestHash'],snapshot_id=snap['snapshotId'])),environment=dict(locale='en-US',timezone='UTC',filesystem_encoding='UTF-8',environment_evidence_file=str(meta/'environment.json'),controlled_paths=dict(checkout_root=cfg['checkout'],isolated_maven_repository=str(out/'m2'),isolated_maven_user_home=str(out/'home'),run_root=str(native)),subject_build_runtime=dict(java_home=str(java)),analyzer_runtime=dict(**jvm,java_executable_sha256=identity(java/'bin/java')['sha256'],release_file_sha256=identity(java/'release')['sha256']),direct_maven=direct),generic_analyzer=dict(executable=str(jar),executable_sha256=identity(jar)['sha256'],main_class=runtime['main_class'],public_argument_policy=runtime['public_argument_policy'],readiness='READY',runtime_manifest_file=str(out/'runtime-manifest.json'),runtime_manifest_file_sha256=identity(out/'runtime-manifest.json')['sha256'],runtime_classpath_artifact_count=len(runtime['artifacts']),runtime_classpath_manifest_hash=runtime['classpath_manifest_sha256']),jdt_adapter=dict(descriptor_hash=jdt['descriptor_hash'],provider_id=jdt['descriptor']['providerId'],frontend_version=jdt['descriptor']['frontendVersion'],checksum_bound_artifact_count=len(jdt['descriptor']['artifacts']),artifact_manifest_file=str(out/'jdt-artifacts.json'),artifact_manifest_file_sha256=identity(out/'jdt-artifacts.json')['sha256']),project_intake=dict(build_model=dict(evidence=cfg['build_descriptor'],kind='MAVEN'),source_roots=dict(included=[dict(path=r['pathPrefix'],role=r['role'],reason=r['reason']) for r in scope['rules'] if r['inclusion']=='INCLUDED'],excluded=cfg['exclusions']),source_scope=dict(version=scope['version'],checksum=scope['checksum']),source_inventory=dict(file=str(meta/'source-inventory.json'),semantic_hash=inv['manifestHash'],included_file_count=len(inv['entries'])),build_unit=dict(language_level=m['languageLevel']),dependency_discovery=dict(effective_pom_file=str(meta/'effective-pom.xml'),dependency_tree_file=str(meta/'dependency-tree.txt'),classpath_manifest_file=str(meta/'compile-classpath.json'),compile_classpath_artifact_count=len(m['compileClasspath']),resolution_pom_and_jar_count=len(m['resolutionArtifacts']),classpath_semantic_hash=m['classpathManifestHash'],maven_model_hash=m['mavenModelHash'],resolution_artifact_manifest_hash=m['resolutionArtifactManifestHash'])),execution_controls=read(assets/'EXECUTION_POLICY.json'),output=dict(root=str(native),create_once=True,overwrite_allowed=False),validation=dict(schema_file=str(schema),schema_sha256=identity(schema)['sha256'],schema_version='2.1'))
 a['authority_seal']=dict(payload_sha256=digest(a));write(out/'authority.yaml',a);return out/'authority.yaml'

def project(assets,out):
 from m2m_adapters.veriarch_java.full_batch import stage_prepare
 from adapter_finish import finish
 native=out/'native-analysis';package=read(native/'analysis-package.json');canonical=native/package['canonical_bundle'];bundle=read(canonical);contracts=read(assets/'SCHEMA_CONTRACTS.json');lock=read(assets/'PARSER_RUNTIME_LOCK.json')
 subject=dict(subject_id='current_monolith',commit=package['subject_commit'],tree=package['subject_git_tree'],input_dir=str(native),intake_kind='ADDITIONAL5_NATIVE',transport_root=str(assets/'contracts'),selected_native=contracts,selected_canonical=identity(canonical),canonical_bundle_sha256=identity(canonical)['sha256'],comparison=dict(producer_commit=lock['producer_commit']),producer=dict(commit=lock['producer_commit'],tree=lock['producer_tree'],runtime_artifact_set_sha256=lock['runtime_artifact_set_sha256']),source_schema=dict(canonical='2.1',static='r2',annotation_wrapper='1.1.0'),selection_reason='Fresh validated analysis package, primary repetition only; no cohort discovery',selection_status='FRESH_VALIDATED')
 config=dict(profile=read(assets/'PROFILE.json'),native_runtime_root=str(assets/'p5/code/consumer_runtime'),renderer_root=str(assets/'renderer'),consumer_python=sys.executable,adapter_root=str(assets/'adapter'),adapter_pin=str(assets/'ADAPTER_PIN.json'))
 work=out/'projection';root,prepared=stage_prepare(config,subject,work);descriptor=finish(config,subject,work,root,prepared)
 from global_k54.source import prepare,source_root_adapter
 source,model,receipt=prepare(descriptor);_,slice_receipt=source_root_adapter(root/'source',descriptor)
 events=Counter((r['kind'],r['declared_target']['status']) for r in bundle['invocation_sites'])
 result=dict(status='RAW_CHECKOUT_PREPARED',parser_executed=True,old_parser_facts_reused=False,descriptor=str(descriptor),descriptor_identity=identity(descriptor),selected_slice=str(root/'source'),checkout=read(out/'PREPARATION_FREEZE.json')['checkout'],producer=subject['producer'],schema=subject['source_schema'],complete_TYPE_count=source['N'],source_files=len(bundle['source_files']),source_identity=identity(out/'intake/subject-content-manifest.json'),coverage=read(root/'coverage.json'),call_and_reference_resolution=[dict(kind=k,status=s,count=n) for (k,s),n in sorted(events.items())],source_admission_receipt=receipt,exact_slice_receipt=slice_receipt,native_package=package,freshness='Two fresh native parser repetitions; only run-1 facts projected; downstream features rebuilt from those fresh facts',generated_policy='Tracked files in declared PRODUCTION roots only; GENERATED roots excluded; no annotation processing/application/test execution; generated members may remain unresolved and are not fabricated')
 write(out/'INPUT_PREPARATION.json',result);return descriptor

def prepare_raw(a):
 assets=a.assets.resolve();out=a.out.resolve();root=a.source_root.resolve();require(not out.exists(),'FRESH_OUTPUT_NAMESPACE_REQUIRED');out.mkdir(parents=True)
 require(git(root,'status','--porcelain')=='','CLEAN_CHECKOUT_REQUIRED');commit=git(root,'rev-parse','HEAD');tree=git(root,'rev-parse','HEAD^{tree}')
 java=a.java_home.resolve();mvn=a.maven_home.resolve();archive=a.maven_archive.resolve()
 require(a.repository_key,'REPOSITORY_KEY_REQUIRED');require(a.production_root,'DECLARED_PRODUCTION_ROOT_REQUIRED')
 binding=dict(distribution_launcher=str(mvn/'bin/mvn'),distribution_launcher_sha256=identity(mvn/'bin/mvn')['sha256'])
 launcher=out/'maven-posix.py';launcher.write_text((HERE/'maven_posix.py').read_text().replace('BINDING = None','BINDING = '+repr(binding)));launcher.chmod(0o755)
 write(launcher.with_suffix('.json'),dict(**binding,purpose='POSIX normalization of quoted MAVEN_OPTS from unchanged pinned producer; no option or artifact change; target path/hash embedded in bound executable',integration_launcher=identity(launcher)))
 direct=dict(executable=str(launcher),executableSha256=identity(launcher)['sha256'],distributionArchive=str(archive),distributionSha256=identity(archive)['sha256'],userSettings=str(out/'settings.xml'),globalSettings=str(out/'global-settings.xml'),distributionProvenance='WRAPPER_DECLARED')
 for n in ('settings.xml','global-settings.xml'):(out/n).write_text('<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0"></settings>\n')
 direct.update(userSettingsSha256=identity(out/'settings.xml')['sha256'],globalSettingsSha256=identity(out/'global-settings.xml')['sha256'])
 cfg=dict(checkout=str(root),repository_key=a.repository_key,commit=commit,tree=tree,roots=[dict(path=p,role='PRODUCTION') for p in a.production_root],exclusions=a.exclude,build_descriptor=a.build_descriptor,java_home=str(java),direct_maven=direct,out=str(out))
 write(out/'PREPARATION_FREEZE.json',dict(version=VERSION,started_UTC=now(),checkout=cfg,adapter_pin=identity(assets/'ADAPTER_PIN.json'),parser_pin=identity(assets/'PARSER_RUNTIME_LOCK.json'),integration={p.name:identity(p) for p in sorted(HERE.iterdir()) if p.is_file()},no_old_scientific_inputs=True,baseline_count_limit=1,experimental_repair='OFF'))
 write(out/'intake-config.json',cfg)
 cp=os.pathsep.join([str(assets/'parser-runtime/parser-real-project-analyzer-0.1.0-SNAPSHOT.jar')]+list(map(str,sorted((assets/'parser-runtime/lib').glob('*.jar')))))
 classes=out/'bridge-classes';classes.mkdir()
 command([java/'bin/javac','-proc:none','-cp',cp,'-d',classes,HERE/'PrepareCheckout.java'],out/'commands/01-compile-bridge.json')
 command([java/'bin/java','-cp',str(classes)+os.pathsep+cp,'org.mono2micro.parser.intake.PrepareCheckout',out/'intake-config.json'],out/'commands/02-fresh-metadata.json')
 auth=authority(cfg,assets,out)
 command([java/'bin/java','-Xmx512m','-jar',assets/'parser-runtime/parser-real-project-analyzer-0.1.0-SNAPSHOT.jar',auth,'VALIDATED_ANALYSIS_PACKAGE'],out/'commands/03-fresh-parser.json')
 require(git(root,'status','--porcelain')=='','CHECKOUT_MUTATED');require(git(root,'rev-parse','HEAD')==commit,'CHECKOUT_CHANGED')
 return project(assets,out)

def baseline(a,descriptor):
 from completion_status_v1 import completion
 from global_k54.source import prepare
 prepare(descriptor) # Fail before provider startup; no scientific inference.
 root=Path(__file__).resolve().parents[4]
 selector=read(root/'components/CURRENT_RELEASE.json')['release_manifest']
 marker=(root/'components'/selector['path']).resolve()
 release=marker.parents[1]
 require(a.release is None or a.release.resolve()==release,'REGISTERED_MAKER_RELEASE_REQUIRED')
 require(identity(marker)['sha256']==selector['sha256'],'MAKER_MANIFEST_IDENTITY')
 for name,expected in read(marker)['files'].items():
  member=(release/name).resolve()
  require(member.is_relative_to(release) and identity(member)['sha256']==expected,'MAKER_RELEASE_DRIFT:'+name)
 code=release/'code';env=dict(os.environ,PYTHONPATH=str(code),PYTHONDONTWRITEBYTECODE='1')
 done=command([sys.executable,'-B','-P','-m','baseline_maker_v1.run','--descriptor',descriptor,'--config',release/'metadata/METHOD_CONFIG.json','--out',a.baseline_out,'--provider-data',a.provider_data,'--cache',a.cache],a.out/'commands/04-baseline.json',env,check=False)
 receipt=a.out/'commands/04-baseline.json'
 return completion(a.baseline_out,descriptor,run_id='current_monolith',process_returncode=done.returncode,subprocess_receipt=dict(path=str(receipt),identity=identity(receipt),record=read(receipt)))

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=['prepare','baseline','run']);p.add_argument('--assets',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 p.add_argument('--release',type=Path,help='Registered SteerDec Maker release for the baseline stage')
 mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--source-root',type=Path);mode.add_argument('--prepared-descriptor',type=Path)
 p.add_argument('--repository-key');p.add_argument('--production-root',action='append');p.add_argument('--exclude',action='append',default=[]);p.add_argument('--build-descriptor',default='pom.xml');p.add_argument('--java-home',type=Path);p.add_argument('--maven-home',type=Path);p.add_argument('--maven-archive',type=Path)
 for n in ('baseline-out','provider-data','cache'):p.add_argument('--'+n,type=Path)
 a=p.parse_args();t=time.perf_counter();verify_assets(a.assets.resolve())
 try:
  if a.prepared_descriptor:
   from global_k54.source import prepare
   require(not a.out.exists(),'FRESH_OUTPUT_NAMESPACE_REQUIRED');a.out.mkdir(parents=True);descriptor=a.prepared_descriptor.resolve();_,_,receipt=prepare(descriptor);write(a.out/'INPUT_PREPARATION.json',dict(status='PREPARED_INPUT',parser_executed=False,source_admission_receipt=receipt,descriptor=str(descriptor),descriptor_identity=identity(descriptor)))
  else:descriptor=prepare_raw(a)
  if a.stage in ('run','baseline'):
   require(all([a.baseline_out,a.provider_data,a.cache]),'BASELINE_ENVIRONMENT_REQUIRED');completion_receipt=baseline(a,descriptor)
  write(a.out/'INTEGRATION_STATUS.json',dict(status='PREPARED' if a.stage=='prepare' else 'BASELINE_SEALED_SUCCESS',completion=None if a.stage=='prepare' else completion_receipt,seconds=time.perf_counter()-t,completed_UTC=now(),descriptor=str(descriptor)))
 except Exception as e:
  write(a.out/'INTEGRATION_STATUS.json',dict(status='BASELINE_UNSEALED' if hasattr(e,'evidence') else 'BLOCKED',completion=getattr(e,'evidence',None),cause=str(e),traceback=traceback.format_exc(),seconds=time.perf_counter()-t,completed_UTC=now(),fallback_to_old_facts=False));raise
if __name__=='__main__':main()
