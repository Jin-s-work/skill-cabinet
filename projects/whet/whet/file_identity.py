"""Execution binding uses Git's owner-executable meaning, not POSIX write bits."""
import hashlib,stat
MODE_CONTRACT='git-owner-executable-v1'
def git_mode_from_posix(mode):return '100755' if mode&stat.S_IXUSR else '100644'
def git_mode(path):return git_mode_from_posix(path.stat().st_mode)
def execution_identity(path):return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),git_mode=git_mode(path))
