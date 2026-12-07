"""Test-only observation of real flock entry; delegates to the unchanged public CLI dispatch."""
import fcntl,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
if sys.argv[1:]==["--probe-exit"]:raise SystemExit(0)
if sys.argv[1:]==["--probe-sleep"]:
 import time
 time.sleep(30)
 raise SystemExit(0)
original=fcntl.flock
def observed(fd,operation):
 if operation==fcntl.LOCK_EX:
  print('LOCK_WAIT_READY '+str(os.getpid()),file=sys.stderr,flush=True)
 return original(fd,operation)
fcntl.flock=observed
from whet.cli import main
raise SystemExit(main(['period-close',*sys.argv[1:]]))
