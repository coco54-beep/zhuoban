"""Double-click entry point for Windows."""
import sys, os, traceback, ctypes
from pathlib import Path

HOME=Path(__file__).resolve().parent
def report(kind,exc,tb):
    msg=''.join(traceback.format_exception(kind,exc,tb))
    try:(HOME/'last_error.txt').write_text(msg,encoding='utf8')
    except OSError:pass
    ctypes.windll.user32.MessageBoxW(None,'桌伴遇到问题。\n'+msg[-580:],'桌伴',16)
sys.excepthook=report
if __name__=='__main__':
    os.chdir(HOME)
    if str(HOME) not in sys.path:sys.path.insert(0,str(HOME))
    from pet import main
    main()
