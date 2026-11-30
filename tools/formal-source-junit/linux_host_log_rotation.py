"""Read only closed original segments; never alter the host directory or its retention."""
import hashlib,json,re,threading,time
from pathlib import Path


class RotationObserver:
    def __init__(self,source:Path,destination:Path):
        self.source,self.destination=source,destination
        destination.mkdir(parents=True,exist_ok=True)
        self.segments={};self.failure=None;self.stopping=threading.Event()
        self.started=time.perf_counter_ns();self.samples=0
        self.thread=threading.Thread(target=self.run,name='owned-log-rotation-observer',daemon=True)
        self.thread.start()

    def capture(self,final=False):
        if not self.source.exists():return []
        assert self.source.is_dir() and not self.source.is_symlink()
        files=sorted(self.source.iterdir())
        assert all(re.fullmatch(r'segment-\d{20}\.jsonl',p.name) and p.is_file() and not p.is_symlink() for p in files)
        assert len(files)<=4
        selected=files if final else files[:-1]
        for file in selected:
            try:data=file.read_bytes()
            except FileNotFoundError:
                assert not final;continue
            assert len(data)<=2048
            digest=hashlib.sha256(data).hexdigest()
            if file.name in self.segments:
                assert self.segments[file.name]['sha256']==digest,'closed original segment changed'
                continue
            assert len(self.segments)<4096 and sum(r['bytes'] for r in self.segments.values())+len(data)<=8*1024*1024
            (self.destination/file.name).write_bytes(data)
            self.segments[file.name]=dict(sha256=digest,bytes=len(data),first_observed_monotonic_ns=time.perf_counter_ns(),phase='after_native_exit' if final else 'closed_before_new_segment')
        return [p.name for p in files]

    def run(self):
        try:
            while not self.stopping.is_set():
                self.capture();self.samples+=1;self.stopping.wait(.05)
        except BaseException as error:self.failure=str(error);self.stopping.set()

    def stop(self,identity=None):
        self.stopping.set();self.thread.join(5)
        assert not self.thread.is_alive(),'owned observer did not stop'
        assert self.failure is None,self.failure
        if identity is not None:assert not identity['State']['Running']
        retained=self.capture(final=True) if identity is not None else None
        manifest=dict(source=str(self.source),started_monotonic_ns=self.started,finished_monotonic_ns=time.perf_counter_ns(),
            samples=self.samples,segments=self.segments,retained=retained,terminal_native_identity=identity,
            observer_started_before_native_create=True,terminal_capture_after_native_exit=identity is not None)
        (self.destination/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        return manifest
