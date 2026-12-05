"""One-time compact report seal; detached delivery/release receipt only."""
from pathlib import Path
import argparse,zipfile
from .common import read,save,sha,require
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--results',type=Path,required=True);ap.add_argument('--archive',type=Path,required=True);a=ap.parse_args()
 require(read(a.results/'VERIFICATION.json')['status']=='PASS' and not a.archive.exists(),'VERIFIED_NEW_ARCHIVE_REQUIRED')
 files={p.relative_to(a.results).as_posix():dict(bytes=p.stat().st_size,sha256=sha(p.read_bytes())) for p in sorted(a.results.rglob('*')) if p.is_file() and p.name!='MANIFEST.json'}
 require(not any('DELIVERY_RECEIPT' in n for n in files),'RECEIPT_MUST_BE_DETACHED');save(a.results/'MANIFEST.json',dict(task='Task56',files=files))
 with zipfile.ZipFile(a.archive,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for n in sorted(list(files)+['MANIFEST.json']):z.write(a.results/n,n)
 with zipfile.ZipFile(a.archive) as z:
  require(z.testzip() is None and set(z.namelist())==set(files)|{'MANIFEST.json'},'ARCHIVE_CRC_COVERAGE')
  for n,v in files.items():require(len(z.read(n))==v['bytes'] and sha(z.read(n))==v['sha256'],'ARCHIVE_MEMBER_HASH')
  breakdown=sorted([dict(member=i.filename,bytes=i.file_size,compressed=i.compress_size) for i in z.infolist()],key=lambda x:-x['compressed'])
 identity=dict(path=str(a.archive),bytes=a.archive.stat().st_size,sha256=sha(a.archive.read_bytes()),CRC='PASS',hashed_members=len(files),total_members=len(files)+1,archive_sealed_once=True,delivery_receipt_detached=True,compressed_size_breakdown=breakdown)
 require(identity['bytes']<=5*1024*1024 or 'SIZE_JUSTIFICATION.json' in files,'COMPACT_PACKAGE_SIZE_JUSTIFICATION_REQUIRED')
 save(a.archive.parent/'SEALED_IDENTITY.json',identity);print('TASK56_SEALED',identity['bytes'],identity['sha256'],flush=True)
if __name__=='__main__':main()
