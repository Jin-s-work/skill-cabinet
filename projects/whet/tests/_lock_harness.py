"""Bounded test-only marker protocol and unconditional subprocess cleanup."""
import os,selectors,time

def wait_marker(child,timeout=10):
 deadline=time.monotonic()+timeout;prelude=[];buffer=b''
 with selectors.DefaultSelector() as selector:
  selector.register(child.stderr,selectors.EVENT_READ)
  while True:
   remaining=deadline-time.monotonic()
   if remaining<=0 or not selector.select(remaining):raise AssertionError('harness lock marker timeout; prelude='+repr(prelude))
   chunk=os.read(child.stderr.fileno(),4096)
   if not chunk:raise AssertionError('harness child exited before lock marker; code='+str(child.poll())+' prelude='+repr(prelude)+repr(buffer))
   buffer+=chunk
   while b'\n' in buffer:
    raw,buffer=buffer.split(b'\n',1);line=(raw+b'\n').decode('utf-8',errors='replace');prelude.append(line)
    if line.startswith('LOCK_WAIT_READY '):return line,prelude

def reap(child,terminate=False,timeout=30):
 if terminate and child.poll() is None:child.terminate()
 error=None
 try:stdout,stderr=child.communicate(timeout=timeout)
 except __import__('subprocess').TimeoutExpired:
  error='harness collection timeout after '+str(timeout)+' seconds'
  child.kill();stdout,stderr=child.communicate(timeout=5)
 return dict(pid=child.pid,exit=child.returncode,stdout=stdout,stderr=stderr,harness_error=error)
