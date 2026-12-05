"""Read-only resource admission for the existing 950 MiB Vultr host.
Candidate constraints, not measured workload acceptance or deployment.
"""
import argparse,json,os,shutil,sys
from pathlib import Path
MIB=1024**2
EXISTING_CAP_MIB=3*128
VERIFY_CAP_MIB=96
RESERVE_MIB=300
MIN_FREE_GIB=5
def evaluate(*,available_mib,free_mib,cpu_count,python_version,existing_active,verify_active):
    reasons=[]
    if available_mib<EXISTING_CAP_MIB+VERIFY_CAP_MIB+RESERVE_MIB:reasons.append("MEMORY_CONCURRENCY")
    if free_mib<(MIN_FREE_GIB+1)*1024:reasons.append("DISK_RESERVE")
    if cpu_count<1:reasons.append("CPU_UNKNOWN")
    if not (tuple(python_version[:2])==(3,12) or tuple(python_version)==(3,14,4)):reasons.append("PYTHON_BASELINE_MISMATCH")
    if existing_active is not True:reasons.append("EXISTING_SERVICE_HEALTH_UNKNOWN")
    if verify_active is not False:reasons.append("VERIFY_ALREADY_ACTIVE_OR_UNKNOWN")
    return {"state":"BLOCKED" if reasons else "RESOURCE_PREFLIGHT_ONLY","reasons":reasons,
            "required_available_mib":EXISTING_CAP_MIB+VERIFY_CAP_MIB+RESERVE_MIB,
            "one_verification_memory_max_mib":VERIFY_CAP_MIB,"one_verification_cpu_quota_percent":20,
            "existing_timer_memory_caps_mib":EXISTING_CAP_MIB,"existing_timer_cpu_caps_percent":60,
            "private_data_authorized":False,"deployment_authorized":False,"encryption_verified":False}
def observed(path):
    fields={}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k,_,v=line.partition(":")
        if k=="MemAvailable":fields[k]=int(v.split()[0])//1024
    return {"available_mib":fields["MemAvailable"],"free_mib":shutil.disk_usage(path).free//MIB,"cpu_count":os.cpu_count() or 0,
            "python_version":list(sys.version_info[:3])}
def main():
    p=argparse.ArgumentParser();p.add_argument("--path",default="/")
    a=p.parse_args()
    # Deliberately no trust in a caller's health flags. Operator must check actual
    # systemd health and exclusivity separately; this CLI never grants admission.
    result=evaluate(**observed(a.path),existing_active=None,verify_active=None)
    print(json.dumps({"observation":observed(a.path),"candidate":result},sort_keys=True))
if __name__=="__main__":main()
