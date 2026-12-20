"""Isolated CUDA inference. Use inherited anonymous pipes, no network service."""
import ctypes, json, os, subprocess, sys, threading, time
from pathlib import Path
import numpy as np


def serve(folder):
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    root = Path(folder)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    lib = root / 'gpu'
    cuda = Path((lib / 'cuda-path.txt').read_text('utf8').strip())
    if not (cuda / 'cudnn64_9.dll').is_file():
        raise RuntimeError('cuDNN missing')
    os.environ['PATH'] = str(lib) + os.pathsep + str(cuda) + os.pathsep + os.environ['PATH']
    handles = [os.add_dll_directory(str(d)) for d in (lib, cuda)]
    runtime = ctypes.WinDLL(str(lib / 'onnxruntime.dll'))
    import speech
    engine = speech.Speaker(root)._build_engine('cuda', lib / 'decoder.gpu.onnx')
    source, dest = sys.stdin.buffer, sys.stdout.buffer
    for line in source:
        text, ref, rate, speed, steps, count = json.loads(line)
        samples = np.frombuffer(source.read(count), dtype='<f4').copy()
        audio = engine.generate(text, ref, samples, rate, speed=speed, num_steps=steps)
        if not ctypes.windll.kernel32.GetModuleHandleW('onnxruntime_providers_cuda.dll'):
            raise RuntimeError('CUDA provider unavailable')
        data = np.asarray(audio.samples, dtype='<f4').tobytes()
        dest.write(('%d %d\n' % (audio.sample_rate, len(data))).encode() + data)
        dest.flush()


class GPU:
    def __init__(self, folder):
        if getattr(sys, 'frozen', False):
            python = Path(os.environ['LOCALAPPDATA']) / 'Programs/Python/Python310/python.exe'
            script = folder / 'gpu' / 'gpu_voice.py'
        else:
            python = Path(sys.executable)
            script = Path(__file__).resolve()
        command = [str(python), '-I', str(script), '--gpu-worker', str(folder)]
        self.folder = folder
        self.failed = False
        self.lock = threading.Lock()
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=3)

    def run(self, text, ref, samples, rate, speed, steps):
        with self.lock:
            p = self.proc
            watchdog = threading.Timer(45, self.close)
            watchdog.daemon = True
            watchdog.start()
            try:
                data = np.asarray(samples, dtype='<f4').tobytes()
                args = [text, ref, rate, speed, steps, len(data)]
                p.stdin.write(json.dumps(args).encode() + b'\n' + data)
                p.stdin.flush()
                sr, size = map(int, p.stdout.readline(100).split())
                if sr != 24000 or not 0 < size < 64000000:
                    raise ValueError('Invalid GPU response')
                x = np.frombuffer(p.stdout.read(size), dtype='<f4')
                if x.nbytes != size or not np.isfinite(x).all() or not x.any():
                    raise ValueError('Invalid GPU audio')
                return x, sr
            finally:
                watchdog.cancel()


if __name__ == '__main__':
    serve(sys.argv[2])
