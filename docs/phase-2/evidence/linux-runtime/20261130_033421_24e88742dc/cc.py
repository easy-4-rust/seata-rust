import subprocess,sys
a=[];skip=False
for v in sys.argv[1:]:
 if skip:skip=False;continue
 if v in ['--target','-target']:skip=True;continue
 if v.startswith('--target='):continue
 a.append(v)
raise SystemExit(subprocess.call(['C:\\Users\\hnxyh\\.local\\tools\\zig-0.16.0\\zig-x86_64-windows-0.16.0\\zig.exe','cc','-target','x86_64-linux-gnu.2.31',*a]))
