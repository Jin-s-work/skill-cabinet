"""Activate a candidate-local Git wrapper and Python audit guard, without global settings."""
import os,sys
from pathlib import Path
def activate(root,out):
 root=Path(root).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);bindir=out/'no-commit-bin';bindir.mkdir(exist_ok=True);policy=root/'scripts/offline_policy';sys.path.insert(0,str(policy));from git_policy import install;install()
 log=out/'no-commit-process.jsonl';os.environ['WHET_NO_COMMIT_LOG']=str(log)
 wrapper=bindir/'git';wrapper.write_text('#!'+sys.executable+'\nimport os,sys\nsys.path.insert(0,'+repr(str(policy))+')\nfrom git_policy import git_allowed,record\nargs=sys.argv[1:]\nok=git_allowed(args)\nrecord(["git",*args],ok,"PATH-wrapper")\nif not ok:\n print("no-commit Git command denied before exec",file=sys.stderr)\n raise SystemExit(126)\nos.execv("/usr/bin/git",["/usr/bin/git",*args])\n');wrapper.chmod(0o755)
 os.environ['PATH']=str(bindir)+os.pathsep+os.environ['PATH'];os.environ['PYTHONPATH']=str(policy)+os.pathsep+str(root/'projects/whet');os.environ['GIT_CONFIG_GLOBAL']=os.devnull;os.environ['GIT_CONFIG_NOSYSTEM']='1';return log
