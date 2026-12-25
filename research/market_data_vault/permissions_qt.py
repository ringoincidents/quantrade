import os
import stat
import subprocess

def private_permissions(path):
    if os.name != "nt":
        st = path.stat()
        return st.st_uid == os.getuid() and not stat.S_IMODE(st.st_mode) & 0o077
    if any(p.is_junction() or p.is_symlink() for p in (path, *path.parents)):
        return False
    script = """
$ErrorActionPreference = 'Stop'
$sid = [Security.Principal.SecurityIdentifier]
$me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$acl = [IO.Directory]::GetAccessControl($env:QT_CHECK_DIR)
if ($acl.GetOwner($sid).Value -ne $me) {exit 1}
$rules = $acl.GetAccessRules($true,$true,$sid)
if (!$rules.Count) {exit 1}
foreach ($rule in $rules) {
 if ($rule.AccessControlType -eq 'Allow' -and
     $rule.IdentityReference.Value -notin @($me,'S-1-5-18','S-1-5-32-544','S-1-3-4')) {exit 1}
}
exit 0
"""
    shell = os.path.join(os.environ["SystemRoot"],"System32","WindowsPowerShell","v1.0","powershell.exe")
    return subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",script],
                          env=dict(os.environ,QT_CHECK_DIR=str(path),PSMODULEPATH=os.path.join(os.path.dirname(shell),"Modules")),timeout=15,
                          creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
