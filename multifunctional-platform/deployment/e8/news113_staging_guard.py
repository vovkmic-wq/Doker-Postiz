import os
if not __debug__: raise RuntimeError("C05_CHECKS_REQUIRED")
import storage_admission as a
from storage_governance_runtime import evaluate_runtime_storage
with a.snapshot_admission_lock():
 env=os.environ
 assert env["EDITORIAL_STORAGE_ADMISSION_MODE"]=="required"
 r=a.check_storage_admission("new_collection",instance_id="news-ru-production-vm113",profile="news")
 d=a._input_directory(env)
 p,h=a._read_only_json(d,"policy.json",mount_env=env)
 j,k=a._read_only_json(d,"snapshot.json",mount_env=env)
 assert h==r["policy_sha256"] and k==r["snapshot_sha256"] and a._published_snapshot_ready_sha256(d,k,mount_env=env)
 report=evaluate_runtime_storage(j,p)
 if r['reason_code']=='STORAGE_ADMISSION_ALLOWED' and r['allowed'] is True:
  print('C05_STAGING_ONLY')
 elif (r['reason_code']=='STORAGE_ADMISSION_CLASS_BUDGET_EXCEEDED' and r['allowed'] is False
       and report.get('retention_apply_allowed') is True
       and report['gates'].get('retention_apply')=='requires_concrete_archive_package'
       and report['issues']==[{'code':'HOT_DATA_CLASS_BUDGET_EXCEEDED','scope':'news.editorial-state'}]):
  print('C05_STAGING_ONLY')
 else:
  raise RuntimeError(r['reason_code'])
