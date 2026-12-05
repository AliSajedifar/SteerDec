"""Allowlisted upstream fixture restoration; no partition or score inputs."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import argparse,time,zipfile,io
import numpy as np
from global_k57.features import calibrate,combine
from .common import *

NAMES={'SOURCE_FEATURES':'source_features_sha256','VOCABULARY':'vocabulary_sha256','SOURCE_CALIBRATION':'calibration_sha256','TERM_DECISIONS':'term_decisions_sha256','K_DECISION':'K_decision_sha256','PREPARED_A':'prepared_A_receipt_sha256'}

def stage(root,durable):
    root=Path(root);durable=Path(durable);tick=time.perf_counter();started=now();meta=root/'metadata';fixtures=read(meta/'FROZEN_INPUT_IDENTITIES.json')['fixtures'];routes=read(meta/'PARENT_ROUTES.json')
    target=durable/'inputs';require(not target.exists(),'NEW_INPUT_NAMESPACE');target.mkdir();records={};blocked={};archives={}
    def archive(path,expected):
        if str(path) not in archives:
            body=Path(path).read_bytes();require(sha(body)==expected,'PARENT_ARCHIVE_HASH');z=zipfile.ZipFile(io.BytesIO(body));require(z.testzip() is None,'PARENT_CRC');archives[str(path)]=(z,read_json(z.read('MANIFEST.json'))['files'])
        return archives[str(path)]
    def read_json(body):return json.loads(body)
    def fallback(name,f):
        parent=routes['Task60'];z,manifest=archive(parent['drive_archive'],parent['sha256']);key=f['original_run_id']
        combined={'K_DECISION':'K_DECISIONS.json','PREPARED_A':'PREPARED_A_RECEIPTS.json','TERM_DECISIONS':'TERM_TABLE.json'}
        if name in combined:
            member=combined[name];body=z.read(member);require(sha(body)==manifest[member]['sha256'],'UPSTREAM_PARENT_MEMBER');obj=read_json(body)[key]
            if name=='TERM_DECISIONS':obj={r['TYPE']:{k:v for k,v in r.items() if k not in ('TYPE','exact_name')} for r in obj}
            return raw(obj),dict(archive=parent['drive_archive'],archive_sha256=parent['sha256'],member=member,selection=key,original_container_sha256=sha(body),mechanical_projection=True)
        expected=f['hashes'][NAMES[name]]
        refs=read_json(z.read('PARENT_REFERENCES.json'));parent_list=[dict(drive_path=parent['drive_archive'],sha256=parent['sha256'])]+list(refs['parents'].values())
        for p in parent_list:
            zz,mm=archive(p['drive_path'],p['sha256'])
            for member,item in mm.items():
                if item['sha256']==expected:
                    body=zz.read(member);require(sha(body)==expected,'EXACT_UPSTREAM_PARENT_BYTES')
                    return body,dict(archive=p['drive_path'],archive_sha256=p['sha256'],member=member,sha256=expected,bytes=len(body))
        raise FileNotFoundError('AUTHENTICATED_UPSTREAM_OBJECT_UNAVAILABLE:'+name)
    for fixture in fixtures:
        subject=fixture['subject'];ft=time.perf_counter();fdir=target/subject;fdir.mkdir();objects={};files={};reconstruction={}
        try:
            for name,hashkey in NAMES.items():
                path=Path(fixture['primary_work_locator'])/(name+'.json');expected=fixture[hashkey] if name=='PREPARED_A' else fixture['hashes'][hashkey]
                if path.exists():body=path.read_bytes();route=dict(path=str(path),copied_exact_saved_bytes=True)
                else:body,route=fallback(name,fixture)
                obj=read_json(body);require(digest(obj)==expected,'FIXTURE_OBJECT_IDENTITY:'+subject+':'+name)
                (fdir/(name+'.json')).write_bytes(body);objects[name]=obj;files[name]=dict(file=name+'.json',file_bytes=len(body),file_sha256=sha(body),content_sha256=digest(obj),route=route)
            source=objects['SOURCE_FEATURES'];vocab=objects['VOCABULARY'];cal=objects['SOURCE_CALIBRATION'];terms=objects['TERM_DECISIONS'];kd=objects['K_DECISION'];prepared=objects['PREPARED_A']
            require(kd==fixture['original_K_decision'] and kd['chosen_K']==fixture['committed_K'],'ORIGINAL_COMMITTED_K')
            require(source['N']==fixture['N'] and digest(source['type_ids'])==fixture['hashes']['type_order_sha256'],'COMPLETE_TYPE_ORDER')
            require(source['D_sha256']==fixture['hashes']['D_sha256'] and source['descriptor_sha256']==fixture['hashes']['descriptor_sha256'],'SOURCE_IDENTITY')
            require([r['type_id'] for r in source['semantic']]==source['type_ids'],'PACKAGE_ORDER')
            packages=[r['package'] if isinstance(r['package'],str) and r['package'] else None for r in source['semantic']]
            require(digest(packages)==fixture['hashes']['package_mapping_sha256'],'EXACT_PACKAGES')
            a=None;failed_routes=[]
            for base in ('primary_work_locator','byte_identical_backup_locator'):
                path=Path(fixture[base])/'PREPARED_A.npy'
                if not path.exists():failed_routes.append(dict(path=str(path),status='ABSENT'));continue
                body=path.read_bytes();candidate=np.load(io.BytesIO(body),allow_pickle=False)
                if sha(candidate.tobytes(order='C'))==fixture['hashes']['A_sha256']:
                    a=candidate;(fdir/'A.npy').write_bytes(body);aroute=dict(path=str(path),status='EXACT_SAVED_ARRAY',container_sha256=sha(body));break
                failed_routes.append(dict(path=str(path),status='RAW_HASH_MISMATCH',actual=sha(candidate.tobytes())))
            if a is None:
                rt=time.perf_counter();a,_,features=combine(source,vocab,{h:r['terms'] for h,r in terms.items()},cal)
                require(sha(a.tobytes())==fixture['hashes']['A_sha256'],'EXACT_A_RECONSTRUCTION_REQUIRED')
                np.save(fdir/'A.npy',a,allow_pickle=False);aroute=dict(status='EXACT_PINNED_HELPER_RECONSTRUCTION',helper='unchanged global_k57.features.combine');reconstruction['A_seconds']=time.perf_counter()-rt
            require(str(a.dtype)==fixture['A_dtype'] and list(a.shape)==fixture['A_shape'] and np.array_equal(a,a.T) and np.isfinite(a).all() and np.all(a>=0) and np.all(np.diag(a)==0),'EXACT_A_CONTRACT')
            require(sha(a.tobytes())==prepared['features']['A']['sha256']==fixture['hashes']['A_sha256'],'PREPARED_A_MATCH')
            l0=None;lroute=None
            for base in ('primary_work_locator','byte_identical_backup_locator'):
                for name in ('L0.npy','SOURCE_L0.npy'):
                    path=Path(fixture[base])/name
                    if path.exists():
                        body=path.read_bytes();candidate=np.load(io.BytesIO(body),allow_pickle=False)
                        if candidate.dtype==np.float64 and candidate.shape==a.shape and sha(candidate.tobytes())==fixture['hashes']['L0_sha256']:
                            l0=candidate;lroute=dict(status='EXACT_SAVED_ARRAY',path=str(path));break
                if l0 is not None:break
            if l0 is None:
                rt=time.perf_counter();_,l0,recovered=calibrate(source,vocab)
                require(recovered==cal and sha(l0.tobytes())==fixture['hashes']['L0_sha256'],'EXACT_L0_AND_CALIBRATION_RECONSTRUCTION')
                lroute=dict(status='EXACT_PINNED_HELPER_RECONSTRUCTION',helper='unchanged global_k57.features.calibrate',complete_calibration_match=True);reconstruction['L0_seconds']=time.perf_counter()-rt
            require(l0.dtype==np.float64 and l0.shape==a.shape and np.isfinite(l0).all(),'EXACT_L0_CONTRACT');np.save(fdir/'L0.npy',l0,allow_pickle=False)
            save(fdir/'PACKAGES.json',packages)
            arrays={name:dict(file=name+'.npy',npz_key=subject+'__'+name,shape=list(arr.shape),dtype=str(arr.dtype),order='C',raw_sha256=sha(arr.tobytes(order='C')),container_sha256=sha((fdir/(name+'.npy')).read_bytes())) for name,arr in [('A',a),('L0',l0)]}
            records[subject]=dict(status='VERIFIED',N=source['N'],K=kd['chosen_K'],cap=source['N']//2,K_current_origin=K_ORIGIN,original_K_decision=kd,original_K_origin=kd['origin'],objects=files,arrays=arrays,A_route=aroute,A_routes_unavailable_or_rejected=failed_routes,L0_route=lroute,numerical_reconstruction_seconds=reconstruction,type_order=source['type_ids'],TYPE_names=[r['label'] for r in source['semantic']],packages=packages,hashes=fixture['hashes'],input_directory=str(fdir),restore_verification_seconds=time.perf_counter()-ft)
            for p in fdir.iterdir():p.chmod(0o444)
            print('TASK62_INPUT_VERIFIED',subject,source['N'],kd['chosen_K'],aroute['status'],lroute['status'],flush=True)
        except (ValueError,AssertionError,FileNotFoundError) as exc:
            blocked[subject]=dict(status='BLOCKED_INPUT',reason=str(exc));print('TASK62_INPUT_BLOCKED',subject,str(exc),flush=True)
    receipt=dict(mode=MODE,started_UTC=started,completed_UTC=now(),seconds=time.perf_counter()-tick,inputs=records,blocked=blocked,intended_order=[f['subject'] for f in fixtures],saved_upstream_inputs_reused=True,historical_partitions_or_scores_in_builder=False,fresh_end_to_end=False,provider_loads=0,model_calls=0)
    save(durable/'INPUT_BINDINGS.json',receipt)
    for z,_ in archives.values():z.close()
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True,type=Path);p.add_argument('--durable',required=True,type=Path);args=p.parse_args();stage(args.root,args.durable)
