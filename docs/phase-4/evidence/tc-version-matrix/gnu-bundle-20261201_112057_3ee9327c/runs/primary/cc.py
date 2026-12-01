import subprocess,sys
zig='C:/Users/hnxyh/.local/tools/zig-0.16.0/zig-x86_64-windows-0.16.0/zig.exe'
arguments=[];skip=False
for value in sys.argv[1:]:
    if skip:skip=False;continue
    if value in ['--target','-target']:skip=True;continue
    if value.startswith('--target='):continue
    arguments.append(value)
raise SystemExit(subprocess.call([zig,'cc','-target','x86_64-linux-gnu.2.31',*arguments]))
