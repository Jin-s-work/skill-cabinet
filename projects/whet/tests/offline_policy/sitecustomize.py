import sys,os
sys.dont_write_bytecode=True
def guard(event,args):
 if event in ('socket.connect','socket.bind','socket.getaddrinfo','socket.sendto','os.system','os.posix_spawn','os.posix_spawnp','os.exec'):raise RuntimeError('r3 side effect denied')
 if event=='subprocess.Popen':
  command=args[1]
  if isinstance(command,str) or not isinstance(command,(list,tuple)) or os.path.basename(str(command[0])) not in ('python','python3','python3.14'):raise RuntimeError('r3 only Python child allowed')
  if '-c' in command or '-m' in command and command[command.index('-m')+1] not in ('whet','unittest'):raise RuntimeError('r3 child scope denied')
sys.addaudithook(guard)
