"""Deny external IP networking; allow local git and local process execution."""
import ipaddress
import socket
import sys
sys.dont_write_bytecode=True
def guard(event,args):
 if event not in {'socket.connect','socket.bind','socket.sendto','socket.getaddrinfo'}:return
 if event=='socket.getaddrinfo':
  host=args[0]
  if host in (None,'localhost','127.0.0.1','::1'):return
  try:
   if ipaddress.ip_address(host).is_loopback:return
  except ValueError:pass
  raise RuntimeError('external network denied')
 sock=args[0]
 if sock.family==socket.AF_UNIX:return
 address=args[-1]
 if isinstance(address,tuple):
  try:
   if ipaddress.ip_address(address[0]).is_loopback:return
  except ValueError:pass
 raise RuntimeError('external network denied')
sys.addaudithook(guard)

from git_policy import install
install()
