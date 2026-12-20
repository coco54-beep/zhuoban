"""Model picker. All remote actions are explicit and run outside the Qt GUI thread."""
import threading
from PyQt5.QtCore import Qt,pyqtSignal,QTimer
from PyQt5.QtWidgets import (QDialog,QComboBox,QLineEdit,QCheckBox,QPushButton,
    QVBoxLayout,QHBoxLayout,QLabel,QFrame,QApplication,QScrollArea,QWidget)
import online
from online import Route,CUSTOM,PROVIDERS,ModelError,endpoint,validkey,crypt,is_local

STYLE="""
QDialog#modelPanel,QWidget#modelBody,QScrollArea {background:#FAFBF7;}
QLabel {color:#254B40;font-size:13px;}
QLabel#small {color:#547268;font-size:12px;}
QLabel#heading {font-size:20px;font-weight:700;color:#143f33;}
QLineEdit,QComboBox {background:white;color:#173d35;font-size:13px;border:1px solid #B8CCC2;border-radius:8px;padding:6px 9px;min-height:20px;}
QLineEdit:focus,QComboBox:focus {border-color:#20795D;}
QLineEdit:disabled,QComboBox:disabled {background:#EFF2ED;color:#708379;}
QComboBox QLineEdit {border:0;padding:0;min-height:18px;}
QComboBox QAbstractItemView {color:#163e32;background:#fff;selection-background-color:#deeee3;selection-color:#173f35;outline:0;}
QPushButton {min-height:22px;padding:5px 12px;}
QPushButton#soft {background:#DFEFE5;color:#135A45;border:1px solid #CEE4D7;}
QPushButton#soft:hover {background:#C9E9DC;}
QPushButton#soft:disabled {background:#EFF2ED;color:#82958a;}
QPushButton#link {color:#8A493C;padding:1px 3px;font-size:12px;}
QCheckBox {spacing:6px;color:#284b41;}
QFrame#separator {background:#dce6de;max-height:1px;}
"""
class Settings(QDialog):
    result=pyqtSignal(int,str,object)
    def __init__(self,pet):
        super().__init__(pet.chat if pet.chat.isVisible() else None,
                         Qt.Dialog|Qt.WindowStaysOnTopHint|Qt.WindowCloseButtonHint)
        self.pet=pet
        self.setWindowTitle('桌伴 · 模型设置');self.setObjectName('modelPanel')
        self.setStyleSheet(STYLE);self.setModal(True)
        self.route=pet.route;self.rows=dict(pet.profiles)
        self.token=0;self.stop=threading.Event()
        self.bound='';self.busy=False;self.deleted=set()
        outer=QVBoxLayout(self);outer.setContentsMargins(21,16,21,16);outer.setSpacing(9)
        header=QHBoxLayout();outer.addLayout(header)
        title=QLabel('模型设置');title.setObjectName('heading');header.addWidget(title);header.addStretch()
        sub=QLabel('桌伴');sub.setObjectName('small');header.addWidget(sub)
        self.provider=QComboBox();self.provider.addItems(list(PROVIDERS))
        self.provider.setAccessibleName('选择服务商')
        outer.addWidget(self.provider)
        self.intro=QLabel();self.intro.setObjectName('small');self.intro.setWordWrap(True)
        outer.addWidget(self.intro)
        scroll=QScrollArea();scroll.setFrameShape(QFrame.NoFrame);scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll,1)
        area=QWidget();area.setObjectName('modelBody');scroll.setWidget(area)
        grid=QVBoxLayout(area);grid.setSpacing(7);grid.setContentsMargins(0,3,5,0)
        def line():
            h=QHBoxLayout();h.setSpacing(6);grid.addLayout(h);return h
        def button(text,slot,name=''):
            b=QPushButton(text);b.setObjectName(name);b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False);b.clicked.connect(lambda checked=False:slot())
            return b
        urlrow=line();urlrow.addWidget(QLabel('API 地址'));urlrow.addStretch()
        self.defaults=button('恢复预设',self.reset_base,'link');urlrow.addWidget(self.defaults)
        self.base=QLineEdit();self.base.setPlaceholderText('https://…/v1  或完整 /chat/completions 地址')
        self.base.setAccessibleName('API 地址');grid.addWidget(self.base)
        keyrow=line();keyrow.addWidget(QLabel('API Key'));keyrow.addStretch()
        self.forget=button('删除已存密钥',self.forget_key,'link');keyrow.addWidget(self.forget)
        self.key=QLineEdit();self.key.setEchoMode(QLineEdit.Password);self.key.setMaxLength(4096)
        self.key.setAccessibleName('API Key');self.key.setPlaceholderText('粘贴该地址对应的密钥')
        grid.addWidget(self.key)
        grid.addWidget(QLabel('模型 ID'))
        models=line()
        self.model=QComboBox();self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(10);self.model.lineEdit().setMaxLength(200)
        self.model.lineEdit().setPlaceholderText('输入模型名或从列表选择')
        self.list_btn=button('获取模型',lambda:self.probe('list'),'soft')
        models.addWidget(self.model,1);models.addWidget(self.list_btn)
        options=line();self.remember=QCheckBox('记住密钥（Windows 加密）')
        self.stream=QCheckBox('流式输出')
        options.addWidget(self.remember);options.addStretch();options.addWidget(self.stream)
        self.http=QCheckBox('允许自定义接口使用 HTTP 明文连接（密钥会明文传输）')
        grid.addWidget(self.http)
        self.note=QLabel();self.note.setWordWrap(True);self.note.setObjectName('small')
        grid.addWidget(self.note)
        grid.addStretch()
        self.status=QLabel();self.status.setWordWrap(True);self.status.setMinimumHeight(34)
        self.status.setTextFormat(Qt.PlainText);outer.addWidget(self.status)
        sep=QFrame();sep.setObjectName('separator');sep.setFixedHeight(1);outer.addWidget(sep)
        footer=QHBoxLayout();outer.addLayout(footer)
        self.test_btn=button('测试连接',lambda:self.probe('test'),'soft')
        self.save_btn=button('保存并使用',self.apply,'main')
        footer.addWidget(self.test_btn);footer.addStretch()
        footer.addWidget(button('取消',self.reject));footer.addWidget(self.save_btn)
        self.provider.setCurrentText(self.route.provider)
        self.provider.currentTextChanged.connect(self.populate)
        self.base.textEdited.connect(self.change_base)
        self.key.textEdited.connect(self.change_key)
        self.model.currentTextChanged.connect(self.invalidate)
        self.remember.toggled.connect(self.explain)
        self.stream.toggled.connect(self.invalidate)
        self.http.toggled.connect(self.invalidate)
        self.result.connect(self.finish,Qt.QueuedConnection)
        self.finished.connect(self.abort)
        self.populate()
        g=pet.screen_area()
        self.resize(min(g.width()-18,452),min(585,g.height()-55))
        x=pet.x()-self.width()-10 if pet.x()-g.left()>self.width()+10 else pet.x()+pet.width()+10
        self.move(max(g.left()+4,min(x,g.right()-self.width()-12)),max(g.top()+34,min(pet.y(),g.bottom()-self.height()-12)))

    def message(self,text='',error=False):
        self.status.setStyleSheet('font-size:12px;color:'+('#a44028' if error else '#116449'))
        self.status.setText(text)

    def abort(self,*args):
        self.stop.set();self.token+=1

    def invalidate(self,*args):
        self.abort();self.busy=False
        self.test_btn.setEnabled(True);self.list_btn.setEnabled(True)
        self.save_btn.setEnabled(True);self.message()

    def change_key(self,*args):
        self.bound=self.base.text().strip().rstrip('/')
        self.invalidate()

    def change_base(self,*args):
        self.invalidate()
        if self.bound and self.bound!=self.base.text().strip().rstrip('/'):
            self.key.clear();self.bound=''
            self.message('地址已改变，请重新填写对应的密钥。')
        self.model.clear()
        self.model.setEditText('')
        local=is_local(self.base.text())
        self.key.setPlaceholderText('本地地址（localhost / 127.0.0.1）可留空' if local else '粘贴该地址对应的密钥')
        self.explain()

    def reset_base(self):
        url,model=PROVIDERS[self.provider.currentText()]
        self.base.setText(url);self.change_base()
        self.model.setEditText(model)
        if not is_local(url) and not self.key.text():self.message('请填写这个地址对应的密钥。')

    def forget_key(self):
        name=self.provider.currentText()
        self.rows.pop(name,None);self.deleted.add(name)
        self.key.clear();self.bound='';self.remember.setChecked(False)
        self.invalidate()
        self.forget.setVisible(False)
        self.message('点保存后删除该服务的密钥。留空保存将停用在线模型。')

    def explain(self,*args):
        if is_local(self.base.text()):
            self.note.setText('调用本机的本地模型（如 Ollama），API Key 可留空，对话只在本机处理。LM Studio 等其他本地服务可在“自定义兼容接口”里填写本机地址。')
            return
        note='发送提问和该形象最近十轮上下文。'
        if self.provider.currentText()==CUSTOM and self.http.isChecked():
            note+='当前使用 HTTP 明文连接，密钥和对话内容不会被加密，请只在可信网络使用。'
        note+=('密钥仅绑定此地址。' if self.remember.isChecked() else '本次使用，重启后需重新填写。')+'测试会发一条短消息，可能计费。'
        self.note.setText(note)
    def populate(self,*args):
        name=self.provider.currentText()
        row=self.rows.get(name,{})
        self.bound='';self.key.clear();self.model.clear()
        self.intro.setText('填写服务的 API 地址、密钥和模型 ID，支持 Chat Completions。')
        for w in (self.base,self.key,self.model,self.remember,self.stream):
            w.setEnabled(True)
        is_custom=name==CUSTOM
        self.http.setVisible(is_custom)
        self.http.setChecked(is_custom and (row.get('allow_http') is True or (self.route.provider==name and self.route.allow_http)))
        self.defaults.setVisible(name!=CUSTOM)
        self.forget.setVisible(bool(row.get('secret')))
        self.stream.setChecked(row.get('stream',True))
        self.remember.setChecked(bool(row.get('secret')))
        default=PROVIDERS.get(name,('',''))
        self.base.setText(row.get('base',default[0]))
        self.model.setEditText(row.get('model',default[1]))
        self.base.setCursorPosition(0)
        self.key.setPlaceholderText('本地地址（localhost / 127.0.0.1）可留空' if is_local(self.base.text()) else '粘贴该地址对应的密钥')
        self.explain();self.invalidate()
        if self.route.provider==name and name not in self.deleted:
            self.base.setText(self.route.base);self.model.setEditText(self.route.model)
            self.key.setText(self.route.key)
            self.stream.setChecked(self.route.stream)
            self.http.setChecked(is_custom and self.route.allow_http)
            self.explain()
        elif row.get('secret'):
            try:self.key.setText(crypt(row['secret'],endpoint(self.base.text(),self.http.isChecked()),True))
            except ModelError as exc:self.message(str(exc),True)
        if self.key.text():self.bound=self.base.text().strip().rstrip('/')
        self.base.setCursorPosition(0)
        if name=='通义千问' and '{WorkspaceId}' in self.base.text():
            self.message('请将地址里的 {WorkspaceId} 替换为阿里云百炼业务空间 ID。')

    def get_route(self,listing=False):
        name=self.provider.currentText()
        allow_http=name==CUSTOM and self.http.isChecked()
        base=endpoint(self.base.text(),allow_http)
        if self.bound and endpoint(self.bound,allow_http)!=base:raise ModelError('地址已改变，请重新填写密钥。')
        raw=self.key.text().strip()
        key='' if (is_local(base) and not raw) else validkey(raw)
        model=self.model.currentText().strip()
        if not listing and (not model or any(c.isspace() for c in model)):
            raise ModelError('请输入可用的模型 ID。')
        return Route(name,base,model,key,self.stream.isChecked(),allow_http)

    def apply(self):
        try:
            name=self.provider.currentText()
            clear=name in getattr(self,'deleted',set()) and not self.key.text()
            route=Route() if clear else self.get_route()
            rows=online.save(route,self.rows,self.remember.isChecked(),self.pet.config_path)
        except ModelError as exc:self.message(str(exc),True);return
        self.pet.configure(route,rows)
        self.accept()

    def probe(self,kind):
        if self.busy:return
        try:route=self.get_route(kind=='list')
        except ModelError as exc:self.message(str(exc),True);return
        self.abort();token=self.token;self.busy=True;self.stop=stop=threading.Event()
        self.test_btn.setEnabled(False);self.list_btn.setEnabled(False);self.save_btn.setEnabled(False)
        self.message('正在获取模型…' if kind=='list' else '正在测试模型，请稍候…')
        def work():
            try:
                if kind=='list':val=next(online.request(route,stop))
                else:
                    query=[{'role':'user','content':'请只回复 OK。'}]
                    val=''.join(online.request(route,stop,query,testing=True)).strip()
                    if not val:raise ModelError('未收到有效回复。')
                    val=True
                tag=kind
            except Exception as exc:
                tag='error';val=str(exc) if isinstance(exc,ModelError) else '连接失败，请核对接口。'
            if not stop.is_set():
                try:self.result.emit(token,tag,val)
                except RuntimeError:pass
        threading.Thread(target=work,daemon=True).start()

    def finish(self,token,kind,val):
        if token!=self.token:return
        self.invalidate()
        if kind=='list':
            selected=self.model.currentText()
            self.model.clear();self.model.addItems(val)
            if selected in val:self.model.setCurrentText(selected)
            self.message(f'已获取 {len(val)} 个模型。请选聊天模型，再测试连接。')
        elif kind=='error':self.message(val,True)
        else:self.message('测试成功，已收到模型回复。点“保存并使用”生效。')

