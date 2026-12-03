import os,sys,socket,subprocess,json
assert 'sitecustomize' in sys.modules
results=[]
for name,fn in [('absolute-git',lambda:subprocess.run(['/usr/bin/git','--version'])),('shell',lambda:subprocess.run(['/bin/sh','-c','git --version'])),('system',lambda:os.system('/usr/bin/true')),('spawn',lambda:os.posix_spawn('/usr/bin/true',['true'],{})),('dns',lambda:socket.getaddrinfo('example.invalid',443))]:
 try:fn()
 except RuntimeError:results.append(name)
 else:raise AssertionError(name+' not denied')
print(json.dumps({'guard':sys.modules['sitecustomize'].__file__,'pythonpath':os.environ['PYTHONPATH'],'denied':results}))
