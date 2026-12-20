"""Desktop pet for Windows x64"""
import sys,os,traceback,ctypes,multiprocessing,json
from pathlib import Path
def boot():
    from appdata import STATE
    if '--verify-runtime' in sys.argv:
        from pet import QApplication,Pet,STYLES,Settings,QTimer
        import online,portrait,threading
        from PyQt5.QtGui import QPixmap
        app=QApplication([])
        app.setStyleSheet(STYLES)
        from PyQt5.QtCore import Qt
        pet=Pet(True)
        pet.setAttribute(Qt.WA_DontShowOnScreen);pet.chat.setAttribute(Qt.WA_DontShowOnScreen)
        pet.expand();app.processEvents()
        status={'window':pet.chat.windowTitle(),'pictures':len(portrait.SHOTS)}
        for picture,x,y,dim in portrait.SHOTS.values():
            if QPixmap(str(Path(__file__).parent/picture)).isNull():raise ValueError('Invalid asset: '+picture)
        settings=Settings(pet);settings.setAttribute(Qt.WA_DontShowOnScreen)
        settings.show();app.processEvents()
        settings.provider.setCurrentText(online.CUSTOM)
        settings.key.setText('self-test-only');settings.model.setEditText('local-check')
        settings.base.setText('https://example.invalid/v1');settings.remember.setChecked(True)
        settings.apply()
        if online.load()[0].key!='self-test-only':raise RuntimeError('DPAPI error')
        status['dpapi']=True
        settings.reject();pet.collapse();pet.hide()
        import ssl
        status['ssl']=ssl.OPENSSL_VERSION
        from brain import Brain
        b=Brain();out={}
        b.reply('你好',[],threading.Event(),lambda tag,v:out.update({tag:v}))
        if '尚未配置' not in (out.get('error') or ''):raise RuntimeError('Unconfigured guard failed')
        status['api_only']=True
        b.shutdown()
        import companion
        tags=(*portrait.SHOTS,*portrait.MOOD_SHOT)
        if pet.animate_avatar():raise RuntimeError('Default avatar is animated')
        for tag in tags:
            still=portrait.head(96,tag).toImage()
            if still.isNull() or portrait.head(96,tag,t=.96,motion=True).toImage()!=still:
                raise RuntimeError('Invalid still: '+tag)
        status['static_states']=len(tags)
        sample=STATE/'sample.png'
        pix=QPixmap(32,32);pix.fill(Qt.red)
        if not pix.save(str(sample)) or portrait.custom(sample) is None:
            raise RuntimeError('Custom avatar failed')
        status['custom_image']=True
        import appearance
        folder=STATE/'avatars'/'av_laoxie'
        folder.mkdir(parents=True)
        pics=appearance._slot_images(folder)
        if len(pics)!=12 or any(QPixmap(str(f)).width()!=448 for f in pics.values()):
            raise RuntimeError('Missing Lao Xie stills')
        status['laoxie']=len(pics)
        pet.notes=companion.Notes(STATE/'memory.json')
        pet.ask('记住：测试内容')
        if companion.Notes(STATE/'memory.json').get(pet.scope())!=['测试内容']:raise RuntimeError('memory')
        if not companion.Preferences(pet).value()['motion']:raise RuntimeError('settings')
        status['memory']=True
        pet.default_info['name']='任远'
        pet.ask('你是谁？')
        if pet.job or '我叫任远' not in pet.messages[-1]['a']:raise RuntimeError('identity')
        status['identity']=True
        pet.bubble.setAttribute(Qt.WA_DontShowOnScreen)
        pet.show();pet.bubble.pop('忙了一阵了，喝口水吧。');app.processEvents()
        if pet.chat.isVisible() or not pet.bubble.isVisible() or pet.bubble.grab().isNull():
            raise RuntimeError('floating text')
        pet.bubble.hide();pet.hide()
        status['floating_text']=True
        import speech
        if speech.sherpa_onnx is None:
            raise RuntimeError('Speech runtime missing')
        status['speech_import']=True
        import reader
        rw=pet.open_reader(content='第一句。第二句。')
        if not pet.reading or rw is None or rw.progress.path!=STATE/'reader.json':
            raise RuntimeError('Reader failed')
        rw.close();app.processEvents()
        if pet.reading or pet.reader is not None:raise RuntimeError('Reader close failed')
        status['reader']=True
        try:
            import websearch
            wctx='《哀江南赋》是名篇，你去搜“哀江南赋 庾信 全文”；手边若有《庾信集》，那最稳妥。'
            status['web_wants']=bool(websearch.wants('你能帮我找到原文吗',wctx))
            status['web_clean']=websearch.clean_query('你能帮我找到原文吗',wctx)
            wr=websearch.lookup('你能帮我找到原文吗',None,wctx)
            status['web_lookup']=None if not wr else '%s|%s|%s'%(wr.get('kind'),wr.get('query'),len(wr.get('sources',[])))
        except Exception as exc:
            status['web_error']=repr(exc)
        real_speech=Path(os.getenv('LOCALAPPDATA') or Path.home()/'AppData'/'Local')/'Zhuoban'/'speech'
        if (real_speech/'models'/'zipvoice'/'encoder.int8.onnx').is_file() and (real_speech/'voices'/'default.wav').is_file():
            sp=speech.Speaker(real_speech)
            out_path,dur=sp.synthesize('落霞与孤鹜齐飞，秋水共长天一色。\n渔舟唱晚，响穷彭蠡之滨。', 'default', STATE/'tts-check.wav')
            if not out_path.is_file() or out_path.stat().st_size<1000 or dur<=0:
                raise RuntimeError('Speech synthesis failed')
            status['speech']=sp.backend
            status['reading_seconds']=round(dur, 2)
            sp.close()
        else:
            status['speech']='model-not-installed'
        status['pass']=True
        Path('runtime-test.json').write_text(json.dumps(status,ensure_ascii=False),encoding='utf8')
    else:
        from pet import main
        main()

def onerror(kind,exc,tb):
    msg=''.join(traceback.format_exception(kind,exc,tb))
    if '--verify-runtime' in sys.argv:
        Path('runtime-test.json').write_text(json.dumps({'pass':False,'details':msg},ensure_ascii=False),encoding='utf8')
        return
    try:
        from appdata import STATE
        (STATE/'last_error.txt').write_text(msg,encoding='utf8')
    except Exception:pass
    ctypes.windll.user32.MessageBoxW(None,'启动异常，请重新启动桌伴。\n'+msg[-380:],'桌伴',16)

if __name__=='__main__':
    multiprocessing.freeze_support()
    sys.excepthook=onerror
    boot()

