"""桌伴的本地活动、记忆、互动和设置。"""
import ctypes, json, random, re, time
from datetime import datetime
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QDialog, QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QLineEdit,QCheckBox,QSpinBox,QListWidget,QMessageBox,QApplication,QAbstractItemView)

DEFAULTS=dict(schedule=True, proximity=True, emotion=True, motion=True,
              proactive=True, minutes=10, quiet_from=22, quiet_to=8, web=True,
              miss=True, miss_minutes=30, speech_status=True)
EMOTIONS={'happy':'开心','curious':'疑惑','serious':'认真','care':'关心'}
ACTIVITY={'read':'看书','write':'记笔记','tea':'喝茶','nap':'打盹'}
def options(pref):
    raw=pref.get('companion',{})
    if not isinstance(raw,dict):raw={}
    result=DEFAULTS.copy()
    for k,v in raw.items():
        if k in result and type(v) is type(result[k]):
            if type(v)==int:
                if k=='minutes' and not (1<=v<=120):continue
                if k=='miss_minutes' and not (1<=v<=240):continue
                if k in ('quiet_from','quiet_to') and not (0<=v<24):continue
            result[k]=v
    return result

def quiet(hour,start,end):
    return start<=hour<end if start<=end else hour>=start or hour<end

def period(hour):
    if hour<6 or hour>=23:return '夜间'
    if hour<9:return '清晨'
    if hour<12:return '上午'
    if hour<14:return '午间'
    if hour<18:return '下午'
    return '晚上'

WEIGHTS={'夜间':(1,0,1,18),'清晨':(6,2,4,0),'上午':(3,8,2,0),
         '午间':(2,1,4,6),'下午':(3,7,4,1),'晚上':(8,2,3,2)}
def activity(hour,last='',schedule=True):
    weights=list(WEIGHTS[period(hour)] if schedule else (1,1,1,1))
    if last in ACTIVITY:weights[list(ACTIVITY).index(last)]=0
    return random.choices(list(ACTIVITY),weights)[0]

def duration(mode,hour,schedule):
    if schedule and period(hour)=='夜间' and mode=='nap':return random.uniform(150,280)
    if schedule and period(hour)=='午间' and mode=='nap':return random.uniform(45,90)
    return random.uniform(6,10) if mode=='tea' else random.uniform(15,32)

def emotion(question,answer=''):
    for content in (question,answer):
        for key,words in (
            ('care','不开心|很累|好累|好烦|压力|疲惫|难过|伤心|焦虑|失落|失眠|心烦|沮丧|担心|委屈|害怕|崩溃|想哭|😢|😭'),
            ('serious','认真|严肃|重要|紧急|注意安全|危险|风险|警告|错误|报错|失败|故障|异常|检查|核对|分析|排查'),
            ('happy','开心|哈哈|谢谢|感谢|真棒|太棒|太好了|喜欢|成功|好消息|恭喜|搞定|好耶|高兴|快乐|😊|😄|🎉'),
            ('curious','疑惑|不懂|不明白|不理解|怎么|为什么|为啥|什么|难道|奇怪|[?？]|🤔')):
            if re.search(words,content):return key
    return ''

def greeting(hour):
    return random.choice([period(hour)+'好，有什么新鲜事？','我在呢，想聊点什么？','来啦，今天想做点什么？'])

def nudge(hour,mode):
    lines={'清晨':'早呀，今天想先做哪件事？','上午':'忙了一阵了，喝口水吧。','午间':'到午休时间了，我也歇一会儿。','下午':'下午好，起来走两步吗？','晚上':'辛苦啦，今天有什么开心的事？','夜间':'夜深了，我陪你收个尾吧。'}
    return random.choice([lines[period(hour)],{'tea':'我刚泡好一杯茶，你也喝口水吧。','read':'我先看会儿书，有事点我就好。','write':'刚记了点东西。要一起理理思路吗？','nap':'我先眯一会儿，需要我就点一下。'}[mode]])

def miss_nudge(hour,mode):
    lines=['忙了好一阵啦，点我一下嘛，我在这儿呢。','我一直在桌角等你，忙完记得来看看我。',
           '好久没理我啦，喝口水的工夫和我说句话吧。','你专心忙你的，我就是冒个泡，让你知道我还在。',
           '还在忙呀？累了就点我聊两句。','我悄悄看你很久了，要不要歇一会儿？']
    return random.choice(lines)

class LastInput(ctypes.Structure):
    _fields_=[('size',ctypes.c_uint32),('tick',ctypes.c_uint32)]
def idle_seconds():
    # Windows only exposes the time of the last input event here.
    try:
        info=LastInput(ctypes.sizeof(LastInput),0)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return ((ctypes.windll.kernel32.GetTickCount()-info.tick)&0xffffffff)/1000
    except (AttributeError,OSError):pass
    return None

def fullscreen():
    try:
        from ctypes import wintypes
        user=ctypes.windll.user32
        user.GetForegroundWindow.restype=wintypes.HWND
        win=user.GetForegroundWindow()
        if not win:return False
        rect=wintypes.RECT()
        name=ctypes.create_unicode_buffer(128)
        user.GetClassNameW(wintypes.HWND(win),name,128)
        if name.value in ('Progman','WorkerW','Shell_TrayWnd'):return False
        if user.GetWindowRect(wintypes.HWND(win),ctypes.byref(rect)):
            for s in QApplication.screens():
                g=s.geometry()
                if rect.left<=g.left() and rect.top<=g.top() and rect.right>g.right() and rect.bottom>g.bottom():return True
    except (AttributeError,OSError):pass
    return False

class Reminders:
    def __init__(self,now):
        self.last=-1e12
        self.started=now
        self.sent=False;self.idle_start=None
    def due(self,now,idle,hour,opt):
        if idle is None:return False
        if idle<5 or (self.idle_start is not None and now-idle>self.idle_start+2):self.sent=False
        self.idle_start=now-idle
        if not opt['proactive'] or self.sent:return False
        if min(idle,now-self.started)<60*opt['minutes'] or now-self.last<1800:return False
        return not quiet(hour,opt['quiet_from'],opt['quiet_to'])
    def mark(self,now):
        self.last=now;self.sent=True

class Notes:
    def __init__(self,path):
        self.path=path;self.data={};self.read_error=False
        if path is None:return
        try:
            raw=json.loads(path.read_text('utf8'))
            if not isinstance(raw,dict):raise ValueError()
            for k,v in raw.items():
                key=tuple(json.loads(k))
                if not all(isinstance(x,str) for x in key) or not isinstance(v,list) or not all(isinstance(x,str) for x in v):raise ValueError()
                self.data[key]=v
        except FileNotFoundError:pass
        except (OSError,ValueError,TypeError):self.read_error=True
    def get(self,key):
        return list(self.data.get(key,[]))
    def commit(self,data):
        if self.read_error:raise OSError('无法读取已有记忆，已保留原文件。')
        if self.path is not None:
            tmp=self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({json.dumps(k,ensure_ascii=False):v for k,v in data.items() if v},ensure_ascii=False),encoding='utf8')
            tmp.replace(self.path)
        self.data=data
    def put(self,key,items):
        if len(items)>20 or any(not (1<=len(s)<=120) for s in items):
            raise ValueError('最多 20 条，每条 1 到 120 字。')
        self.commit({**self.data,key:list(dict.fromkeys(items))})
    def remove_avatar(self,aid):
        if any(k[:2]==('avatar',aid) for k in self.data):
            self.commit({k:v for k,v in self.data.items() if k[:2]!=('avatar',aid)})

def command(text):
    if text in ('查看记忆','我的记忆','管理记忆'):return ('view','')
    match=re.fullmatch(r'(?:请|帮我)?(记住|忘记)\s*[：:]\s*(.*)',text)
    if match:return match.groups()
    return None

class Bubble(QLabel):
    """A passive line of text. Never focus, start a chat or send a message."""
    def __init__(self,pet):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowDoesNotAcceptFocus)
        self.pet=pet
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setTextFormat(Qt.PlainText)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def pop(self,line,anchor=None):
        p=self.pet if anchor is None else anchor
        rect=p.frameGeometry()
        area=self.pet.screen_area(rect.center())
        font=QFont('Microsoft YaHei UI',14,QFont.DemiBold)
        font.setPixelSize(15)
        from PyQt5.QtGui import QFontMetrics
        text=QFontMetrics(font).elidedText(' '.join(line.split()),Qt.ElideRight,max(1,area.width()-12))
        if not text:
            self.hide()
            return
        self.setText(text)
        path=QPainterPath()
        path.addText(0,0,font,text)
        bounds=path.boundingRect().toAlignedRect()
        self.letters=path.translated(5-bounds.left(),5-bounds.top())
        self.setFixedSize(bounds.width()+10,bounds.height()+10)
        x=rect.center().x()-self.width()//2
        y=rect.top()-self.height()-5
        if y<area.top():y=rect.bottom()+6
        self.move(max(area.left(),min(x,area.right()-self.width()+1)),
                  max(area.top(),min(y,area.bottom()-self.height()+1)))
        self.show()
        self.update()
        self.timer.start(6000)

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.strokePath(self.letters,QPen(QColor(12,31,28,75),4.2,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        painter.strokePath(self.letters,QPen(QColor(14,38,33,235),2.5,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        painter.fillPath(self.letters,QColor('#ffffff'))
        painter.end()

    def mousePressEvent(self,event):
        self.hide()
        event.accept()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)


class Panel(QDialog):
    def __init__(self,pet,title):
        super().__init__(pet.dialog_parent())
        self.pet=pet
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags()|Qt.WindowStaysOnTopHint)
        self.setStyleSheet("""
          QDialog {background:#F6FAF7}
          QLineEdit,QListWidget,QSpinBox {background:white;border:1px solid #bfd8ca;border-radius:7px;padding:6px}
          QCheckBox {spacing:8px;padding:3px}
          QListWidget::item {padding:6px}
          QListWidget::item:selected {background:#cee8db;color:#194f40}
        """)
        self.box=QVBoxLayout(self);self.box.setContentsMargins(20,18,20,18);self.box.setSpacing(10)
        self.text(title,'title')
        self.setMinimumWidth(425)
    def text(self,line,style='minor'):
        l=QLabel(line);l.setTextFormat(Qt.PlainText);l.setObjectName(style);l.setWordWrap(True)
        self.box.addWidget(l);return l
    def row(self):
        r=QHBoxLayout();self.box.addLayout(r);return r
    def button(self,r,name,fn,main=False):
        b=QPushButton(name);b.setAutoDefault(False)
        if main:b.setObjectName('main')
        b.clicked.connect(lambda checked=False:fn());r.addWidget(b);return b

class Preferences(Panel):
    def __init__(self,pet):
        super().__init__(pet,'陪伴设置')
        self.checks={};self.spins={}
        def check(k,name):
            w=QCheckBox(name);w.setChecked(pet.opt[k]);self.checks[k]=w;self.box.addWidget(w)
        def spin(row,k,a,b,suffix):
            w=QSpinBox();w.setRange(a,b);w.setValue(pet.opt[k]);w.setSuffix(suffix)
            self.spins[k]=w;row.addWidget(w)
        check('schedule','按时段安排活动')
        self.text('上午和下午多写字，午间打盹，晚上看书，深夜多休息。')
        check('proximity','鼠标靠近时抬头，点击时随机打招呼')
        check('emotion','根据对话切换表情')
        check('motion','播放自定义 GIF 和形象角标动画')
        check('web','联网查询（天气、新闻等实时信息）')
        self.text('开启后，遇到天气、新闻等实时问题会借助公开网络服务查询：天气使用 Open-Meteo（没提城市时用本机 IP 粗略定位），其他问题使用必应搜索。只发送查询词，不发送聊天记录和密钥；查不到时直接说明。')
        self.box.addSpacing(5)
        check('speech_status','显示朗读状态提示')
        self.text('朗读时在聊天窗口显示“正在生成语音…”或“正在朗读 · 形象声线”；关闭后不显示文字提示，按钮仍会变成“停止”并可随时停止朗读。')
        self.box.addSpacing(5)
        check('proactive','电脑空闲时主动说句话')
        r=self.row();r.addWidget(QLabel('连续空闲'));spin(r,'minutes',1,120,' 分钟');r.addStretch()
        r=self.row();r.addWidget(QLabel('免打扰'));spin(r,'quiet_from',0,23,' 时');r.addWidget(QLabel('至'));spin(r,'quiet_to',0,23,' 时');r.addStretch()
        self.text('免打扰起止相同表示全天允许。每次空闲只提醒一次，至少间隔 30 分钟。全屏、聊天、暂停或隐藏时不提醒。')
        self.box.addSpacing(5)
        check('miss','很久没点桌伴时也主动冒个泡')
        r=self.row();r.addWidget(QLabel('超过'));spin(r,'miss_minutes',1,240,' 分钟');r.addWidget(QLabel('没互动'));r.addStretch()
        self.text('即使你一直在用电脑，只要超过设定时间没点过桌伴、没和它说话，它也会冒出来打个招呼。免打扰、全屏、聊天、暂停或隐藏时不提醒；每次冒泡后至少再等同样长的时间。')
        self.text('只显示一行悬浮文字，6 秒后消失。点文字收起，点头像聊天。提醒不调用模型。')
        for k,w in self.spins.items():
            if k=='miss_minutes':continue
            self.checks['proactive'].toggled.connect(w.setEnabled)
            w.setEnabled(pet.opt['proactive'])
        self.checks['miss'].toggled.connect(self.spins['miss_minutes'].setEnabled)
        self.spins['miss_minutes'].setEnabled(pet.opt['miss'])
        r=self.row();self.button(r,'预览悬浮文字',self.preview);r.addStretch()
        self.button(r,'取消',self.reject);self.button(r,'保存',self.accept,True)
    def preview(self):
        anchor=self.pet if self.pet.isVisible() else self
        self.pet.bubble.pop(nudge(datetime.now().hour,'tea'),anchor)
    def value(self):
        return {**{k:w.isChecked() for k,w in self.checks.items()},**{k:w.value() for k,w in self.spins.items()}}

class MemoryPanel(Panel):
    def __init__(self,pet):
        super().__init__(pet,'独立记忆')
        self.key=pet.scope()
        self.text(' · '.join([pet.display_name(),pet.route.provider,pet.route.model or '未配置']),'')
        builtin=pet.character_memories(pet.display_name()) if hasattr(pet,'character_memories') else None
        if builtin:
            self.text('原著记忆（%s 内置，只读，共 %d 条，不占下方条数）' % (pet.display_name(),len(builtin)))
            self.builtin=QListWidget();self.builtin.setWordWrap(True)
            self.builtin.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.builtin.setSelectionMode(QAbstractItemView.NoSelection)
            self.builtin.addItems(builtin);self.builtin.setMaximumHeight(240)
            self.builtin.setStyleSheet('QListWidget {background:#EEF4EF;color:#33534A;}')
            self.box.addWidget(self.builtin)
        self.text('独立记忆按形象和模型分别保存在本机，之后向这个模型提问时会一并发送；删除记忆不会清除已有聊天。')
        self.list=QListWidget();self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.addItems(pet.notes.get(self.key));self.box.addWidget(self.list)
        r=self.row();self.entry=QLineEdit();self.entry.setMaxLength(120)
        self.entry.setPlaceholderText('例如，我喜欢简短的中文回答')
        r.addWidget(self.entry,1);self.button(r,'添加',self.add)
        self.entry.returnPressed.connect(self.add)
        self.text('聊天时也可以输入「记住：内容」「忘记：内容」或「查看记忆」。独立记忆最多 20 条，每条 120 字。')
        r=self.row();self.button(r,'删除选中',self.remove);self.button(r,'清空',self.list.clear);r.addStretch()
        self.button(r,'取消',self.reject);self.button(r,'保存',self.accept,True)
        self.resize(480,620 if builtin else 440)
    def remove(self):
        for item in self.list.selectedItems():self.list.takeItem(self.list.row(item))
    def add(self):
        s=self.entry.text().strip()
        if s and not self.list.findItems(s,Qt.MatchExactly):
            if self.list.count()>=20:
                QMessageBox.information(self,'独立记忆','已经有 20 条，请先删除一条。');return
            self.list.addItem(s);self.list.scrollToBottom()
        self.entry.clear()
    def accept(self):
        self.add()
        if self.entry.text().strip():return
        try:self.pet.notes.put(self.key,[self.list.item(i).text() for i in range(self.list.count())])
        except (OSError,ValueError):
            QMessageBox.warning(self,'独立记忆','保存失败，原有记忆已保留。');return
        super().accept()

