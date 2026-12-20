# -*- coding: utf-8 -*-
import sys, os, json, time, random, threading, html, traceback, math
from pathlib import Path
from PyQt5.QtCore import (Qt, QRectF, QPoint, QTimer, QEvent, QObject,
                          pyqtSignal, QSharedMemory, QLockFile, QUrl, QBuffer, QIODevice)
from PyQt5.QtGui import (QPainter,QColor,QPen,QFont,QIcon,QPixmap,QPainterPath,
                         QCursor,QTextCursor,QImage,QFontMetrics,QDesktopServices)
from PyQt5.QtWidgets import (QApplication,QWidget,QFrame,QVBoxLayout,QHBoxLayout,
                             QLabel,QPushButton,QTextBrowser,QLineEdit,QMenu,
                             QGraphicsDropShadowEffect,QSystemTrayIcon,QDialog,
                             QMessageBox,QShortcut,QSizePolicy,QFileDialog,QInputDialog)
from PyQt5.QtGui import QKeySequence
from brain import Brain,identity_key,role_prompt,direct_answer,context_turns,intent
from portrait import portrait,head
import online,appearance,markdown_lite,companion,websearch,image_input,speech,worlds,reader
from datetime import datetime
from model_settings import Settings

from appdata import STATE
SETTINGS=STATE/'preferences.json'
AVATAR_DIR=SETTINGS.parent/'avatars'
CHATS=SETTINGS.parent/'chats.json'
IMAGE_FILTER='图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)'
STYLES="""
QWidget {font-family:'Microsoft YaHei UI';font-size:13px;color:#213E3B}
QFrame#card {background:#FAFBF7; border:1px solid #C4D9CF; border-radius:19px}
QFrame#entry {background:white;border:1px solid #A6C8BA;border-radius:15px}

QLabel#title {font-size:18px;font-weight:700;color:#173f37}
QLabel#minor {font-size:11px;color:#567469}
QLabel#hello {font-size:21px;font-weight:700;color:#1f4f43}
QPushButton {border:none;background:transparent;color:#45675E;border-radius:8px;padding:5px 8px}
QPushButton:hover {background:#E6EEE7;color:#105E4B}
QPushButton:pressed {background:#D1E0D6}
QPushButton:disabled {color:#9daea6}
QPushButton#tab {font-size:12px;border:1px solid #DFE8E0;background:#FFF;border-radius:12px;padding:4px 13px}
QPushButton#tab:checked {background:#D8EEE3;border-color:#C3E1D3;color:#11604F;font-weight:700}
QPushButton#main {background:#196953;color:white;border-radius:10px;padding:7px 14px;font-weight:700}
QPushButton#main:hover {background:#0D5446}
QPushButton#main:disabled {background:#A9BDB0}
QPushButton#tiny {font-size:12px;padding:4px 7px}
QPushButton#pill {background:white;border:1px solid #DCE6DC;border-radius:12px;text-align:left;padding:11px 14px;color:#33534A}
QPushButton#pill:hover {background:#EBF5EB;border-color:#ACD0C0}
QLineEdit {border:none;background:transparent;selection-background-color:#287662;font-size:14px}
QTextBrowser {border:0;background:transparent;selection-background-color:#257660}
QScrollBar:vertical {background:transparent;width:6px}
QScrollBar::handle:vertical {background:#BCD2C5;min-height:26px;border-radius:3px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QMenu {background:#FFFDF8;border:1px solid #CDDDD5;padding:5px}
QMenu::item {padding:7px 24px 7px 16px;border-radius:5px}
QMenu::item:selected {background:#DCEDE3}
QMenu::separator {height:1px;background:#DFE8E1;margin:4px}
QToolTip {background:#173F37;color:white;border:0;padding:6px}
"""
def icon(mode='read',size=128):
    return head(size)

def portrait_head(pet,size=45,shot=None):
    return head(size,shot or pet.shot(),pet.current_images(),pet.fallback_front())

def btn(name,fn,style='',tip=''):
    w=QPushButton(name);w.setObjectName(style);w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(lambda checked=False:fn())
    if tip:w.setToolTip(tip)
    return w

def label(name,style=''):
    w=QLabel(name);w.setObjectName(style);return w

def row(layout,spacing=4):
    l=QHBoxLayout();l.setSpacing(spacing);layout.addLayout(l);return l

def safe(s):
    return html.escape(s).replace('\n','<br>')

class Events(QObject):
    send=pyqtSignal(int,str,object)

class Chat(QWidget):
    def __init__(self,pet):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        self.pet=pet
        self.setWindowTitle('桌伴')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(405,500)
        outer=QVBoxLayout(self);outer.setContentsMargins(12,10,12,16)
        card=QFrame();card.setObjectName('card');outer.addWidget(card)
        shadow=QGraphicsDropShadowEffect(card);shadow.setBlurRadius(18)
        shadow.setOffset(0,3);shadow.setColor(QColor(10,41,35,45));card.setGraphicsEffect(shadow)
        lay=QVBoxLayout(card);lay.setContentsMargins(18,16,18,15);lay.setSpacing(10)
        top=row(lay,5)
        self.logo=QLabel();self.logo.setPixmap(head(45,'wave',pet.current_images(),pet.fallback_front()));top.addWidget(self.logo)
        ttl=QVBoxLayout();ttl.setSpacing(1)
        self.title=label('桌伴','title');self.title.setTextFormat(Qt.PlainText);ttl.addWidget(self.title)
        self.source=label('桌面伙伴','minor');ttl.addWidget(self.source);top.addLayout(ttl);top.addStretch()
        self.settings_btn=btn('模型设置',pet.settings,'tiny','设置在线 API 服务商、密钥和模型')
        top.addWidget(btn('角色',pet.memory_panel,'tiny','编辑当前角色：人设、图片、声线、原著记忆和独立记忆'))
        top.addWidget(self.settings_btn)
        top.addWidget(btn('清空',pet.clear,'tiny','清空本次对话'))
        collapse=btn('×',pet.collapse,'','收起  Esc');collapse.setStyleSheet('font-size:21px;padding:0px 7px')
        top.addWidget(collapse)
        self.placeholder=QWidget()
        column=QVBoxLayout(self.placeholder);column.setContentsMargins(4,2,4,0);column.setSpacing(9)
        column.addStretch()
        self.hi=label('','hello');column.addWidget(self.hi)
        self.desc=label('','minor');self.desc.setWordWrap(True);column.addWidget(self.desc)
        column.addSpacing(5)
        self.prompts=[]
        for i in range(2):
            b=btn('',lambda i=i:pet.ask(self.questions[i]),'pill')
            column.addWidget(b);self.prompts.append(b)
        column.addStretch()
        lay.addWidget(self.placeholder,1)
        self.transcript=QTextBrowser()
        self.transcript.setOpenLinks(False)
        self.transcript.anchorClicked.connect(self.open_link)
        self.transcript.setStyleSheet('font-size:14px')
        lay.addWidget(self.transcript,1)
        self.info=label('','minor');self.info.setWordWrap(True);lay.addWidget(self.info)
        self.speech_status=label('','minor');self.speech_status.setStyleSheet('font-size:12px;color:#116449;font-weight:600')
        self.speech_status.setVisible(False);lay.addWidget(self.speech_status)
        self.image=None
        self.image_bar=QFrame();self.image_bar.setVisible(False)
        ib=QHBoxLayout(self.image_bar);ib.setContentsMargins(6,0,6,0);ib.setSpacing(8)
        self.image_thumb=QLabel();self.image_thumb.setFixedSize(44,44);self.image_thumb.setScaledContents(True)
        ib.addWidget(self.image_thumb)
        ib.addWidget(label('已添加图片，发送时一并提交','minor'),1)
        ib.addWidget(btn('移除',self.remove_image,'tiny','移除待发送的图片'))
        lay.addWidget(self.image_bar)
        entry=QFrame();entry.setObjectName('entry')
        controls=QHBoxLayout(entry);controls.setContentsMargins(12,6,6,6);controls.setSpacing(5)
        self.edit=QLineEdit();self.edit.setMaxLength(800)
        self.edit.returnPressed.connect(self.submit)
        self.edit.installEventFilter(self)
        self.image_btn=btn('图片',self.pick_image,'tiny','添加图片（支持 PNG/JPG/WebP，也可以 Ctrl+V 粘贴截图）')
        self.speak_btn=btn('朗读',self.toggle_speak,'tiny','朗读当前回答；朗读中再点一次停止（切换形象会使用对应声线）')
        self.read_btn=btn('读书',pet.open_reader,'tiny','选择 TXT 文件从某个字开始读，自动保存读书进度')
        self.submit_btn=btn('发送',self.submit,'main')
        controls.addWidget(self.edit,1);controls.addWidget(self.image_btn);controls.addWidget(self.read_btn);controls.addWidget(self.speak_btn);controls.addWidget(self.submit_btn)
        lay.addWidget(entry)
        self.esc=QShortcut(QKeySequence('Esc'),self);self.esc.activated.connect(pet.collapse)
        self.refresh()

    def set_image(self,source):
        try:data,preview=image_input.prepare(source)
        except ValueError as exc:
            self.info.setText(str(exc));return False
        self.image=data
        self.image_thumb.setPixmap(QPixmap.fromImage(preview))
        self.image_bar.setVisible(True)
        self.info.setText('已添加图片。可继续输入问题后发送，或直接发送。')
        return True

    def clear_image(self):
        self.image=None;self.image_thumb.clear();self.image_bar.setVisible(False)

    def remove_image(self):
        self.clear_image();self.sync();self.edit.setFocus()

    def pick_image(self):
        if self.pet.job:return
        path,_=QFileDialog.getOpenFileName(self,'选择图片','',IMAGE_FILTER)
        if path:
            self.set_image(path);self.edit.setFocus()

    def eventFilter(self,obj,event):
        if obj is self.edit and event.type()==QEvent.KeyPress and event.matches(QKeySequence.Paste):
            md=QApplication.clipboard().mimeData()
            if md is not None and not md.hasText():
                if md.hasImage():
                    if self.set_image(QApplication.clipboard().image()):return True
                if md.hasUrls():
                    for url in md.urls():
                        if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in ('.png','.jpg','.jpeg','.webp','.bmp','.gif'):
                            if self.set_image(url.toLocalFile()):return True
        return super().eventFilter(obj,event)

    def submit(self):
        if self.pet.job:self.pet.stop();return
        q=self.edit.text()
        if not q.strip() and not self.image:return
        image=self.image;self.clear_image()
        self.pet.ask(q,image)

    def toggle_speak(self):
        self.pet.speak_latest()

    def on_speech_state(self,kind,aid):
        show=kind in ('loading','reading') and bool(self.pet.opt.get('speech_status',True))
        if kind=='loading':
            self.speech_status.setText('正在生成语音…')
        elif kind=='reading':
            name=self.pet.appearance_name(aid) if aid and (aid=='default' or aid in self.pet.avatars) else self.pet.display_name()
            self.speech_status.setText('正在朗读 · %s声线 · %s' % (name, getattr(self.pet.speech, "backend", "CPU")))
        if show:
            self.speech_status.setVisible(True)
        else:
            if kind=='idle':self.speech_status.clear()
            self.speech_status.setVisible(False)
        self.speak_btn.setText('停止' if kind in ('loading','reading') else '朗读')

    def refresh(self):
        self.clear_image()
        name=self.pet.display_name()
        self.title.setText(self.title.fontMetrics().elidedText(name,Qt.ElideRight,87))
        self.title.setToolTip(name)
        self.hi.setText(self.pet.hello)
        self.desc.setTextFormat(Qt.PlainText)
        self.desc.setText('我叫'+name+'，可以陪你聊天，也能帮你解答问题、整理思路。')
        self.questions=['给我讲个有趣的科学小故事','帮我安排一个 25 分钟的专注计划']
        for i,q in enumerate(self.questions):self.prompts[i].setText(q+'   ↗')
        self.edit.setPlaceholderText('和'+name[:10]+'说点什么…')
        self.display()
        self.sync()

    def sync(self):
        job=self.pet.job
        self.submit_btn.setText('停止' if job else '发送')
        self.settings_btn.setEnabled(not job)
        self.image_btn.setEnabled(not job)
        self.speak_btn.setEnabled(not job or self.pet.speaking)
        self.speak_btn.setText('停止' if self.pet.speaking else '朗读')
        if hasattr(self,'read_btn'):
            self.read_btn.setEnabled(not job)
            self.read_btn.setText('读书中' if self.pet.reading else '读书')
        for b in self.prompts:b.setEnabled(not job)
        if not job:
            route=self.pet.route
            remote=route.online()
            name=route.provider if remote else '未配置在线模型'
            self.source.setText(('本机模型' if online.is_local(route.base) else '在线模型') if remote else '未配置')
            detail=route.model if remote else '请在模型设置中填写 API Key'
            full=name+'  ·  '+detail
            self.info.setToolTip(full)
            self.info.setTextFormat(Qt.PlainText)
            self.info.setText(self.info.fontMetrics().elidedText(full,Qt.ElideRight,242)+'     Esc 收起')

    def display(self):
        msgs=self.pet.messages
        self.placeholder.setVisible(not msgs);self.transcript.setVisible(bool(msgs))
        if not msgs:self.transcript.clear();return
        parts=[]
        for i,m in enumerate(msgs):
            shown=('［图片］ '+safe(m['q'])) if m.get('image') else safe(m['q'])
            parts.append('<table width="100%" cellspacing="0" cellpadding="9"><tr><td bgcolor="#E2F1E7"><b>你</b>　'+shown+'</td></tr></table>')
            parts.append('<p style="line-height:140%;color:#1e4039;margin-top:5px;margin-bottom:1px"><b style="color:#167159">'+safe(self.pet.display_name())+'</b></p>')
            parts.append(markdown_lite.to_html(m['a']) if m['a'] else '<p style="color:#1e4039">…</p>')
        bar=self.transcript.verticalScrollBar()
        bottom=bar.maximum()-bar.value()<20 or self.pet.job!='chat'
        pos=bar.value()
        self.transcript.setHtml(''.join(parts))
        bar.setValue(bar.maximum() if bottom else pos)
    def open_link(self,url):
        if url.scheme() in ('http','https'):QDesktopServices.openUrl(url)
    def closeEvent(self,e):
        e.ignore();self.pet.collapse()


class Pet(QWidget):
    def __init__(self,test=False):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowDoesNotAcceptFocus)
        self.test=test
        self.setWindowTitle('桌伴')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.OpenHandCursor);self.setMouseTracking(True)
        self.setToolTip('单击对话  ·  拖动  ·  右键设置')
        self.pref={}
        if not test:
            try:self.pref=json.loads(SETTINGS.read_text('utf8'))
            except (OSError,ValueError):pass
        self.scale=self.pref.get('size',72)
        if self.scale not in [52,72,96,132,176]:self.scale=72
        self.setFixedSize(self.scale,self.scale)
        self.avatar_dir=AVATAR_DIR
        if not test:
            try:appearance.sync_unified_images(self.avatar_dir)
            except Exception:pass
        self.avatars=appearance.load_all(self.avatar_dir)
        self.default_info=appearance.default_info(self.avatar_dir)
        want=self.pref.get('appearance','default')
        self.appearance=want if want in self.avatars else 'default'
        self.brain=Brain()
        self.config_path=online.CONFIG
        self.route,self.profiles=(online.Route(),{}) if test else online.load(self.config_path)
        self.ev=Events();self.ev.send.connect(self.receive,Qt.QueuedConnection)
        self.job='';self.ticket=0;self.cancel=threading.Event();self.done=threading.Event()
        self.modes={};self.mode='read';self.chats_path=CHATS
        self.start=time.monotonic();self.change=self.start+random.uniform(9,15)
        self.last_interact=self.start;self.last_miss=-1e12
        self.press=None;self.moved=False;self.paused=False;self.since=self.start
        self.last_shot='';self.speaking_until=0
        if not test:self.load_chats()
        self.opt=companion.options(self.pref)
        self.read_aloud=bool(self.pref.get('read_aloud',True))
        self.notes=companion.Notes(None if test else SETTINGS.parent/'memory.json')
        self.reminders=companion.Reminders(self.start)
        self.bubble=companion.Bubble(self)
        self.speaking=False;self.speech_kind='idle'
        self.speech=speech.Speaker(self.avatar_dir.parent/'speech')
        self.speech.notice.connect(self.on_speech_notice)
        self.speech.state.connect(self.on_speech_state)
        self.speech.set_avatar(self.appearance)
        self.next_poll=self.start+1;self.near=False;self.look_until=0;self.next_look=0
        self.hello='你好，今天聊点什么？';self.gesture='wave'
        self.mood='';self.mood_until=0;self.motion_start=self.start;self.previous_mode=''
        self.idle()
        self.reader=None;self.reading=False
        self.chat=Chat(self);self.tray=None
        if self.notes.read_error:self.chat.info.setText('记忆文件读取失败，原文件已保留。')
        if not test and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray=QSystemTrayIcon(QIcon(head(128,'front',self.current_images(),self.fallback_front())),self)
            self.tray.setToolTip('桌伴 · 单击显示，右键设置')
            self.tray.activated.connect(self.tray_action)
            self.tray.show()
        self.restore_pos()
        self.clock=QTimer(self);self.clock.timeout.connect(self.tick);self.clock.start(80)
        self.dialog=None

    def display_name(self):
        return self.appearance_name(self.appearance) or '桌伴'

    def character_memories(self,name):
        if self.appearance=='default':
            return list(self.default_info.get('memories',appearance.DEFAULT_MEMORIES)) if name==appearance.DEFAULT_NAME else None
        av=self.avatars.get(self.appearance)
        return (list(av.get('memories',[])) or None) if av else None

    def scope(self):
        return ('avatar',self.appearance,*self.route.group())

    def chat_key(self):
        # Chat context is shared by all models for the same avatar.
        return ('avatar',self.appearance)

    @property
    def messages(self):
        aid=self.appearance;key=self.chat_key()
        # Pre-1.3 logs have no character identity. Keep a single copy under default.
        legacy=self.route.group()
        if aid=='default' and legacy!=key and legacy in self.modes:
            old=self.modes.pop(legacy)
            self.modes[key]=(old+self.modes.get(key,[]))[-35:]
        # Fold older per-model logs of this avatar into the shared history.
        extras=[k for k in list(self.modes) if k!=key and isinstance(k,tuple) and k[:2]==('avatar',aid)]
        if extras:
            extras.sort(key=lambda k:1 if k[2:]==self.route.group() else 0)
            old=[m for k in extras for m in self.modes.pop(k,[])]
            self.modes[key]=(old+self.modes.get(key,[]))[-35:]
        return self.modes.setdefault(key,[])

    def reset_interaction(self):
        self.mood='';self.mood_until=self.since=self.speaking_until=self.look_until=0
        self.chat.edit.clear();self.chat.refresh();self.bubble.hide()
        if self.chat.isVisible():self.tick()

    def configure(self,route,profiles):
        if self.job:self.stop()
        changed=self.route.group()!=route.group()
        self.route=route;self.profiles=profiles
        if changed:self.reset_interaction()
        else:self.chat.refresh()
        if self.chat.isVisible():self.chat.edit.setFocus()

    def memory_panel(self):
        # 聊天栏“角色”按钮和“查看记忆”指令都打开统一的角色编辑。
        self.edit_appearance()

    def local_command(self,cmd,value):
        if cmd=='view':self.memory_panel();return
        key=self.scope();notes=self.notes.get(key)
        if not value or len(value)>120:
            self.chat.info.setText('请输入 1 到 120 字，例如「记住：我喜欢喝茶」。');return
        if cmd=='记住':
            if value not in notes:notes.append(value)
            msg='记住了，下次提问会发给当前模型。点「记忆」可管理。'
        else:
            if value not in notes:
                self.chat.info.setText('没有找到这条记忆，点「记忆」可直接选择删除。');return
            notes.remove(value);msg='已删除这条记忆。已有聊天记录仍保留。'
        try:self.notes.put(key,notes)
        except ValueError as exc:self.chat.info.setText(str(exc));return
        except OSError:self.chat.info.setText('未能写入记忆，原文件已保留。');return
        self.chat.edit.clear();self.chat.info.setText(msg)
        self.set_mood('happy' if cmd=='记住' else 'serious')

    def preferences(self):
        if self.dialog is not None:return
        self.dialog=companion.Preferences(self)
        try:
            if self.dialog.exec_():
                self.opt=self.dialog.value()
                self.last_shot=''
                self.save();self.look_until=0;self.mood_until=0
                self.chat.on_speech_state(self.speech_kind,self.speech.avatar)
                if not self.paused and not self.chat.isVisible():self.idle()
                self.update()
        finally:
            self.bubble.hide();self.dialog.deleteLater();self.dialog=None

    def settings(self):
        if self.job or self.dialog is not None:return
        self.dialog=Settings(self)
        try:self.dialog.exec_()
        finally:
            self.dialog.key.clear()
            self.dialog.deleteLater()
            self.dialog=None

    def screen_area(self,point=None):
        app=QApplication.instance()
        scr=app.screenAt(point if point is not None else self.geometry().center()) or app.primaryScreen()
        return scr.availableGeometry()

    def restore_pos(self):
        g=QApplication.primaryScreen().availableGeometry()
        x,y=g.right()-self.width()-26,g.bottom()-self.height()-16
        self.place(QPoint(self.pref.get('x',x),self.pref.get('y',y)))

    def place(self,pt):
        g=self.screen_area(pt+QPoint(self.width()//2,self.height()//2))
        x=max(g.left(),min(g.right()-self.width()+1,pt.x()))
        y=max(g.top(),min(g.bottom()-self.height()+1,pt.y()))
        self.move(x,y)
        if self.chat.isVisible():self.align_chat()

    def align_chat(self):
        g=self.screen_area()
        panel=self.chat
        w,h=min(405,g.width()),min(500,g.height())
        panel.setFixedSize(w,h)
        x=self.x()-w+7 if self.x()-g.left()>=w-7 else self.x()+self.width()-7
        y=self.y()+self.height()-h+4
        panel.move(max(g.left(),min(x,g.right()-w+1)),max(g.top(),min(y,g.bottom()-h+1)))

    def save(self):
        if self.test:return
        try:
            self.pref['read_aloud']=bool(self.read_aloud)
            tmp=SETTINGS.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(self.pref,x=self.x(),y=self.y(),size=self.width(),appearance=self.appearance,companion=self.opt)),encoding='utf8')
            tmp.replace(SETTINGS)
        except OSError:pass

    def load_chats(self):
        try:
            data=json.loads(self.chats_path.read_text('utf8'))
            if not isinstance(data,dict):return
            parsed={}
            for k,msgs in data.items():
                if not isinstance(msgs,list):continue
                key=tuple(json.loads(k))
                if not key or not all(isinstance(x,dict) and isinstance(x.get('q'),str) and isinstance(x.get('a',''),str) for x in msgs):continue
                parsed[key]=[dict(q=x['q'],a=x.get('a',''),error=bool(x.get('error',False)),**({'identity':x['identity']} if isinstance(x.get('identity'),str) else {}),**({'image':True} if x.get('image') else {})) for x in msgs][-35:]
            self.modes={};groups={}
            for key,msgs in parsed.items():
                if key[:1]==('avatar',) and len(key)>=2 and isinstance(key[1],str):
                    if len(key)==2:self.modes[key]=msgs
                    else:groups.setdefault(key[1],[]).append((key,msgs))
                else:
                    self.modes[key]=msgs
            for aid,items in groups.items():
                target=('avatar',aid)
                items.sort(key=lambda item:1 if item[0][2:]==self.route.group() else 0)
                old=[m for _,msgs in items for m in msgs]
                self.modes[target]=(old+self.modes.get(target,[]))[-35:]
        except (OSError,ValueError,TypeError,IndexError):pass

    def save_chats(self):
        if self.test:return
        try:
            items=[(json.dumps(list(k),ensure_ascii=False),v) for k,v in self.modes.items() if v]
            tmp=self.chats_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(items),ensure_ascii=False),encoding='utf8')
            tmp.replace(self.chats_path)
        except (OSError,TypeError,ValueError):pass

    def set_mood(self,mood):
        self.mood=mood
        self.mood_until=time.monotonic()+5 if mood else 0
        self.since=0
        self.tick()

    def approach(self,now,pos):
        near=(self.geometry().center()-pos).manhattanLength()<=self.width()+48
        if near and not self.near and now>=self.next_look and self.opt['proximity']:
            self.look_until=now+2.2;self.next_look=now+12
        self.near=near

    def tick(self):
        now=time.monotonic()
        if not self.isVisible():return
        chat=self.chat.isVisible()
        can_idle=not (chat or self.job or self.paused or self.press is not None or self.dialog or
                      QApplication.activeModalWidget() or QApplication.activePopupWidget())
        if chat:
            if self.job=='chat':
                self.mode='talk' if self.messages and self.messages[-1]['a'] else 'think'
            elif self.opt['emotion'] and now<self.mood_until:self.mode=self.mood
            elif now-self.since<1.8:self.mode=self.gesture
            else:self.mode='talk' if now<self.speaking_until else 'chat'
        elif can_idle:
            if now>=self.change:self.idle()
            self.approach(now,QCursor.pos())
            if now>=self.next_poll:
                self.next_poll=now+2
                hour=datetime.now().hour
                quiet=companion.quiet(hour,self.opt['quiet_from'],self.opt['quiet_to'])
                if self.opt['proactive'] and self.reminders.due(now,companion.idle_seconds(),hour,self.opt) and not companion.fullscreen():
                    self.bubble.pop(companion.nudge(hour,self.mode))
                    self.reminders.mark(now);self.last_miss=now
                elif (self.opt['miss'] and now-self.last_interact>=60*self.opt['miss_minutes']
                      and now-self.last_miss>=60*self.opt['miss_minutes'] and not quiet and not companion.fullscreen()):
                    self.bubble.pop(companion.miss_nudge(hour,self.mode))
                    self.last_miss=now
        actual=self.shot()
        changed=actual!=self.previous_mode
        if changed:
            self.previous_mode=actual;self.motion_start=now
        animate=self.animate_avatar()
        if chat and (self.last_shot!=actual or animate):
            self.last_shot=actual
            self.chat.logo.setPixmap(head(45,actual,self.current_images(),self.fallback_front(),now-self.motion_start,animate))
        if changed or (animate and (not self.paused or chat)):self.update()

    def animate_avatar(self):
        return self.opt['motion'] and (self.appearance!='default' or bool(self.default_info['images']))

    def idle(self,activity=None):
        hour=datetime.now().hour
        self.mode=activity or companion.activity(hour,self.mode,self.opt['schedule'])
        self.change=time.monotonic()+companion.duration(self.mode,hour,self.opt['schedule'])
        self.update()

    def shot(self):
        if self.mode in companion.ACTIVITY and not self.paused and time.monotonic()<self.look_until:return 'look'
        return self.mode if self.mode in (*companion.ACTIVITY,*companion.EMOTIONS,'think','wave','talk') else 'front'

    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        p.scale(self.width()/200,self.height()/200)
        moving=self.animate_avatar() and (not self.paused or self.chat.isVisible())
        t=time.monotonic()-self.motion_start if moving else 0
        shot=self.shot()
        portrait(p,shot,'chat' if shot in ('front','look') else self.mode,t,images=self.current_images(),fallback_front=self.fallback_front(),motion=moving)
        p.end()

    def mousePressEvent(self,e):
        self.bubble.hide()
        if e.button() in (Qt.LeftButton,Qt.RightButton):self.last_interact=time.monotonic()
        if e.button()==Qt.LeftButton:
            self.press=e.globalPos();self.base=self.pos();self.moved=False
            self.setCursor(Qt.ClosedHandCursor)
        if e.button()==Qt.RightButton:self.menu(e.globalPos())
    def mouseMoveEvent(self,e):
        if self.press is not None and e.buttons()&Qt.LeftButton:
            delta=e.globalPos()-self.press
            if delta.manhattanLength()>=QApplication.startDragDistance():self.moved=True
            if self.moved:self.place(self.base+delta)
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton and self.press is not None:
            self.press=None;self.setCursor(Qt.OpenHandCursor)
            if self.moved:self.save()
            elif self.chat.isVisible():self.collapse()
            else:self.expand()
    def expand(self):
        self.bubble.hide();self.look_until=0;self.mood_until=0;self.last_interact=time.monotonic()
        self.show();self.raise_()
        self.hello=companion.greeting(datetime.now().hour) if self.opt['proximity'] else '你好，今天聊点什么？'
        self.chat.hi.setText(self.hello)
        self.gesture=random.choice(('wave','chat','think')) if self.opt['proximity'] else 'wave'
        self.since=time.monotonic();self.speaking_until=0;self.align_chat()
        self.chat.show();self.chat.raise_();self.chat.activateWindow()
        self.chat.edit.setFocus(Qt.MouseFocusReason);self.tick()
    def collapse(self):
        self.speech.stop()
        if self.reader is not None:
            self.reader.stop_read()
        if self.job:self.stop()
        self.last_interact=time.monotonic()
        self.reminders.sent=False;self.next_look=time.monotonic()+5;self.chat.hide();self.idle('nap' if self.paused else None)
    def tray_action(self,r):
        if r==QSystemTrayIcon.Trigger:self.expand()
        elif r==QSystemTrayIcon.Context:self.menu(QCursor.pos())

    def menu(self,pos):
        if self.dialog is not None:return
        self.bubble.hide();menu=QMenu(self)
        def action(menu,name,fn,checked=None):
            a=menu.addAction(name);a.triggered.connect(lambda b=False:fn())
            if checked is not None:a.setCheckable(True);a.setChecked(checked)
            return a
        action(menu,'收起对话' if self.chat.isVisible() else '和桌伴聊天',self.collapse if self.chat.isVisible() else self.expand)
        action(menu,'模型设置…',self.settings).setEnabled(not self.job)
        action(menu,'陪伴设置…',self.preferences)
        action(menu,'自动朗读回答',self.toggle_read_aloud,self.read_aloud)
        action(menu,'读书（TXT）…',self.open_reader).setEnabled(not self.job)
        action(menu,'继续活动' if self.paused else '暂停待机动作',self.pause)
        shape=menu.addMenu('切换形象')
        action(shape,self.appearance_name('default'),lambda:self.set_appearance('default'),self.appearance=='default')
        for aid,av in self.avatars.items():
            action(shape,av['name'],lambda a=aid:self.set_appearance(a),self.appearance==aid)
        shape.addSeparator()
        action(shape,'上传新形象…',self.add_avatar)
        action(menu,'角色编辑…',self.edit_appearance).setEnabled(not self.job)
        if self.appearance in self.avatars:
            action(menu,'删除当前形象',self.delete_avatar)
        else:
            if self.default_info['images'] or self.default_info['name']!=appearance.DEFAULT_NAME or self.current_persona()!=appearance.DEFAULT_PERSONA:
                action(menu,'重置默认形象',self.reset_appearance)
        sizes=menu.addMenu('桌伴大小')
        for name,s in [('迷你  52',52),('小巧  72',72),('标准  96',96),('较大  132',132),('大  176',176)]:
            action(sizes,name,lambda s=s:self.resize_pet(s),self.width()==s)
        menu.addSeparator()
        if self.tray:action(menu,'隐藏到托盘' if self.isVisible() else '显示桌伴',self.hide_pet if self.isVisible() else self.show)
        action(menu,'退出桌伴',self.quit)
        menu.exec_(pos);menu.deleteLater()

    def hide_pet(self):
        self.bubble.hide();self.collapse();self.hide()
    def pause(self):
        self.bubble.hide();self.look_until=0;self.paused=not self.paused
        if not self.chat.isVisible():self.idle('nap' if self.paused else 'read')
    def resize_pet(self,size):
        pos=self.geometry().center()-QPoint(size//2,size//2)
        self.setFixedSize(size,size);self.place(pos);self.save()
    def current_images(self):
        if self.appearance=='default':
            return self.default_info['images'] or None
        av=self.avatars.get(self.appearance)
        return dict(av['images']) if av else None
    def fallback_front(self):
        return self.appearance!='default'
    def appearance_name(self,aid):
        if aid=='default':return self.default_info['name']
        av=self.avatars.get(aid)
        return av['name'] if av else appearance.DEFAULT_NAME
    def current_persona(self):
        if self.appearance=='default':return self.default_info.get('persona','')
        av=self.avatars.get(self.appearance)
        return av.get('persona','') if av else ''
    def update_logo(self):
        self.chat.logo.setPixmap(portrait_head(self))
    def set_appearance(self,aid):
        if aid!='default' and aid not in self.avatars:aid='default'
        if self.job:self.stop()
        self.appearance=aid;self.last_shot=''
        self.speech.set_avatar(aid)
        self.reset_interaction()
        self.motion_start=time.monotonic()
        if self.tray:self.tray.setIcon(QIcon(portrait_head(self,128,'front')))
        self.update_logo();self.update();self.save()
    def refresh_appearance(self):
        self.avatars=appearance.load_all(self.avatar_dir)
        self.default_info=appearance.default_info(self.avatar_dir)
        if self.appearance!='default' and self.appearance not in self.avatars:self.appearance='default'
        self.last_shot='';self.update_logo();self.chat.refresh();self.update()
        if self.tray:self.tray.setIcon(QIcon(portrait_head(self,128,'front')))
    def edit_appearance(self):
        if self.dialog is not None:return
        if self.job:
            if self.chat.isVisible():self.chat.info.setText('正在回答，回答结束后再编辑角色。')
            return
        from appearance_editor import Editor
        self.dialog=Editor(self.dialog_parent(),self.avatar_dir,self.appearance,self.refresh_appearance,pet=self)
        try:
            if self.dialog.exec_():self.chat.info.setText('已保存角色修改。')
        finally:
            self.dialog.deleteLater();self.dialog=None
            self.refresh_appearance()
    def reset_appearance(self):
        parent=self.dialog_parent()
        answer=QMessageBox.question(parent,'重置默认形象','恢复默认名称、人设和内置图片吗？聊天和记忆会保留。',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        appearance.reset_default(self.avatar_dir)
        self.refresh_appearance()
    def dialog_parent(self):
        return self.chat if self.chat.isVisible() else None
    def ask_text(self,title,label,text):
        d=QInputDialog(self.dialog_parent())
        d.setWindowTitle(title);d.setLabelText(label);d.setTextValue(text)
        d.setWindowFlags(d.windowFlags()|Qt.WindowStaysOnTopHint)
        d.resize(340,150)
        ok=d.exec_()==QDialog.Accepted
        value=d.textValue();d.deleteLater()
        return value,ok
    def add_avatar(self):
        parent=self.dialog_parent()
        name,ok=self.ask_text('上传新形象','形象名称：','我的形象')
        if not ok:return
        name=name.strip()[:20] or '未命名形象'
        path,_=QFileDialog.getOpenFileName(parent,'选择头像图片','',IMAGE_FILTER)
        if not path:return
        try:aid=appearance.create(self.avatar_dir,name,path)
        except Exception:
            QMessageBox.warning(parent,'上传新形象','图片无法读取，请换一张 PNG/JPG 图片。');return
        self.avatars=appearance.load_all(self.avatar_dir)
        self.set_appearance(aid)
    def delete_avatar(self):
        current=self.avatars.get(self.appearance)
        if not current:return
        parent=self.dialog_parent()
        answer=QMessageBox.question(parent,'删除形象','确定删除形象「%s」吗？这个形象的图片、所有模型下的聊天和记忆会一并删除。'%current['name'],QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        if self.job:self.stop()
        try:self.notes.remove_avatar(self.appearance)
        except OSError:
            QMessageBox.warning(parent,'删除形象','记忆文件写入失败，暂未删除形象。');return
        self.modes={k:v for k,v in self.modes.items() if k[:2]!=('avatar',self.appearance)}
        self.save_chats()
        appearance.delete(self.avatar_dir,self.appearance)
        self.avatars=appearance.load_all(self.avatar_dir)
        self.set_appearance('default')
    def clear(self):
        self.speech.stop();self.stop();self.mood_until=self.speaking_until=0;self.messages.clear();self.chat.refresh();self.chat.edit.clear();self.chat.clear_image();self.save_chats()
    def worker(self,job,call):
        self.ticket+=1;ticket=self.ticket
        self.cancel=cancel=threading.Event();self.done=done=threading.Event()
        self.job=job;self.chat.sync()
        def emit(tag,val=''):
            if not cancel.is_set():self.ev.send.emit(ticket,tag,val)
        def work():
            try:call(cancel,done,emit)
            except Exception:emit('error' if job=='chat' else 'warning','这次操作没能完成，请重试。')
            finally:emit('end')
        threading.Thread(target=work,daemon=True).start()

    def ask(self,q,image=None):
        q=q.strip()
        if (not q and not image) or self.job:return
        if not q:q='请看看这张图片，说说图里有什么。'
        command=None if image else companion.command(q)
        if command:
            if command[0]=='view':self.chat.edit.clear()
            self.local_command(*command);return
        self.speech.stop()
        if self.reader is not None and getattr(self.reader,'_busy',False):
            self.reader.stop_read(quiet=True)
            if hasattr(self,'chat'):self.chat.info.setText('已暂停读书（进度已保存），继续可打开“读书”。')
        self.mood_until=0
        name=self.display_name()
        role=self.current_persona()
        stamp=identity_key(name,role)
        hist=context_turns(self.messages,name,stamp)
        named=bool(self.appearance_name(self.appearance))
        kind='' if image else intent(q,name)
        use_web=bool(self.opt.get('web',True)) and not image
        answer='' if image else direct_answer(q,name,role,named)
        if answer and kind=='weather' and use_web:answer=''
        self.messages.append(dict(q=q,a=answer,identity=stamp,**({'image':True} if image else {})))
        if len(self.messages)>35:self.messages.pop(0)
        self.chat.edit.clear()
        self.chat.display()
        if answer:
            self.chat.sync();self.set_mood('happy')
            self.save_chats();self.speak_answer(answer);self.chat.edit.setFocus()
            return
        route=self.route
        web_context=' '.join(qa+' '+aa for qa,aa in hist[-4:])
        world_context=worlds.build_context(self.appearance,q,web_context,display_name=name)
        persona=role_prompt(name,role,self.notes.get(self.scope()),self.character_memories(name),q,world_context)
        def job(stop,done,emit):
            extra=None
            if use_web and route.online() and websearch.wants(q,web_context):
                emit('status','正在联网查询…')
                extra=websearch.lookup(q,stop,web_context)
                if stop.is_set():return
                if extra is None and kind!='weather':
                    extra={'kind':'failed','text':''}
            if kind=='weather' and not extra and route.online():
                emit('answer',websearch.WEATHER_FALLBACK);return
            if image:self.brain.reply(q,hist,stop,emit,route,persona,extra,image=image)
            else:self.brain.reply(q,hist,stop,emit,route,persona,extra)
        self.worker('chat',job)
        self.chat.edit.setFocus()
    def receive(self,ticket,k,v):
        if ticket!=self.ticket:return
        if k=='end':
            was_chat=self.job=='chat'
            if was_chat and self.messages and not self.messages[-1].get('error'):
                self.speaking_until=time.monotonic()+3
                turn=self.messages[-1]
                self.set_mood(companion.emotion(turn['q'],turn['a']))
                self.speak_answer(turn['a'])
            elif was_chat:self.set_mood('curious')
            self.job='';self.chat.sync()
            if getattr(self,'warning',''):
                self.chat.info.setText(self.warning);self.warning=''
            if was_chat:self.save_chats()
        elif k=='warning':self.warning=v
        elif k=='status':self.chat.info.setText(v)
        elif k in ('answer','error'):
            self.messages[-1].update(a=v,error=k=='error')
            self.chat.info.setText('正在回答…' if k=='answer' else '请稍后重试')
            self.chat.display()
        self.tick()
    def stop(self):
        self.speech.stop()
        if self.reader is not None:self.reader.stop_read()
        self.ticket+=1;self.cancel.set();self.done.set();self.warning=''
        was_chat=self.job=='chat'
        if was_chat:
            self.brain.cancel()
            if self.messages:
                m=self.messages[-1];m['error']=True
                m['a']=(m['a']+'\n（已停止）') if m['a'] else '已停止回答。'
                self.chat.display()
        self.job='';self.chat.sync()
        if was_chat:self.save_chats()
    def toggle_read_aloud(self):
        self.read_aloud=not self.read_aloud
        self.pref['read_aloud']=bool(self.read_aloud)
        if not self.read_aloud:self.speech.stop()
        self.save()
        self.chat.sync()
        if self.chat.isVisible():
            self.chat.info.setText('自动朗读已开启。' if self.read_aloud else '自动朗读已关闭，仍可点“朗读”读当前回答。')

    def speak_answer(self,text):
        if self.test or not self.read_aloud or not text:return
        if self.reading:return
        self.speech.speak(text,self.appearance)

    # ---------- 读书 ----------
    def open_reader(self,path=None,content=None):
        if self.job:
            if self.chat.isVisible():self.chat.info.setText('正在回答，回答结束后再打开读书。')
            return
        import reader
        self.reading=True
        try:
            win=reader.open_reader(self,path=path,content=content)
        except Exception:
            self.reading=False
            raise
        self.chat.sync()
        return win

    def reader_closed(self):
        self.reading=False

    def latest_answer(self):
        for m in reversed(self.messages):
            if not m.get('error') and (m.get('a') or '').strip():
                return m['a']
        return ''

    def speak_latest(self):
        if self.speech.busy():
            self.speech.stop();return
        if self.reader is not None and getattr(self.reader,'_busy',False):
            self.reader.stop_read(quiet=True)
        if self.job:
            if self.chat.isVisible():self.chat.info.setText('正在回答，回答结束后再点“朗读”。')
            return
        answer=self.latest_answer()
        if not answer:
            if self.chat.isVisible():self.chat.info.setText('还没有可以朗读的回答。')
            return
        self.speech.speak(answer,self.appearance)

    def on_speech_state(self,kind,aid):
        self.speaking=kind in ('loading','reading');self.speech_kind=kind
        if self.test:return
        if hasattr(self,'chat'):self.chat.on_speech_state(kind,aid)

    def on_speech_notice(self,msg):
        if self.test:return
        if self.chat.isVisible():self.chat.info.setText(msg)

    def quit(self):
        if self.reader is not None:
            try:self.reader.stop_read();self.reader.close()
            except Exception:pass
        self.bubble.hide();self.speech.close();self.stop();self.save();self.save_chats();self.brain.shutdown()
        if self.tray:self.tray.hide()
        QApplication.quit()

def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app=QApplication(sys.argv);app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('桌伴');app.setStyleSheet(STYLES)
    app.setWindowIcon(QIcon(icon()))
    lock=QLockFile(str(STATE/'pet.lock'))
    if not lock.tryLock(100):
        (STATE/'show.request').touch()
        return
    pet=Pet()
    app.setWindowIcon(QIcon(head(128,'front',pet.current_images(),pet.fallback_front())))
    def check():
        f=STATE/'show.request'
        if f.exists():
            try:f.unlink()
            except OSError:return
            pet.expand()
    wake=QTimer();wake.timeout.connect(check);wake.start(800)
    app.aboutToQuit.connect(pet.brain.shutdown)
    pet.show()
    if '--settings' in sys.argv or not pet.route.online():
        QTimer.singleShot(100,pet.settings)
    app.exec_()
    lock.unlock()

if __name__=='__main__':main()

