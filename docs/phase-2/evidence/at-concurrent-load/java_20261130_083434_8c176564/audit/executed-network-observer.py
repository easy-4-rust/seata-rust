import ctypes,hashlib,json,subprocess,sys,time
from ctypes import wintypes
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
from windows_tcp_table import tcp_rows
P=R/'docs/phase-2/evidence/at-concurrent-load'
leaves=['java_20261130_083434_8c176564','java_20261130_083434_b316dbcb']
kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD
kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
observations={};handles={};ports={};bindings={}
try:
 for leaf in leaves:
  out=P/leaf;commands=json.loads((out/'commands.json').read_bytes())
  create,=[c['argv'] for c in commands if c['label']=='create'];port=int(create[create.index('-p')+1].split(':')[1]);name=create[create.index('--name')+1]
  state=json.loads(subprocess.check_output(['docker','inspect',name],env=__import__('os').environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config')))[0]
  label=create[create.index('--label')+1].split('=',1);assert state['State']['Running'] and state['Config']['Labels'][label[0]]==label[1]
  case,=[p for p in out.iterdir() if p.is_dir() and p.name.endswith('-c8')]
  owned=json.loads((case/'owned-client.json').read_bytes());handle=kernel.OpenProcess(0x00101000,False,owned['pid']);assert handle
  assert kernel.WaitForSingleObject(handle,0)==258,'original native process is not live'
  handles[leaf]=handle;ports[leaf]=port;observations[leaf]=[]
  bindings[leaf]=dict(pid=owned['pid'],container_id=state['Id'],database_port=port,owned_process=owned,
      helper_sha256=hashlib.sha256((R/'tools/formal-source-junit/windows_tcp_table.py').read_bytes()).hexdigest())
 while handles:
  for leaf in list(handles):
   live=kernel.WaitForSingleObject(handles[leaf],0)==258
   port=ports[leaf];pid=bindings[leaf]['pid']
   rows=[r for r in tcp_rows(pid=0,remote_port=port,state=11) if r['LocalAddress']==r['RemoteAddress']=='127.0.0.1']
   active=[r for r in tcp_rows(pid=pid,remote_port=port) if r['LocalAddress']==r['RemoteAddress']=='127.0.0.1']
   observations[leaf].append(dict(monotonic_ns=time.perf_counter_ns(),original_process_live=live,
       client_time_wait=len(rows),native_database_sockets=len(active)))
   destination=Path('D:/Temp')/(leaf+'-network.json')
   destination.write_text(json.dumps(dict(binding=bindings[leaf],samples=observations[leaf]),indent=2)+'\n')
   if not live:kernel.CloseHandle(handles.pop(leaf))
  if handles:time.sleep(5)
finally:
 for handle in handles.values():kernel.CloseHandle(handle)
