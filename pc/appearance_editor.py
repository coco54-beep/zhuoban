"""Unified role editor: name, persona, 12 action images, ZipVoice voice and memories."""
from pathlib import Path
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPlainTextEdit,QPushButton,
                             QFrame,QScrollArea,QWidget,QFileDialog,QMessageBox,QTabWidget,
                             QListWidget,QAbstractItemView)
import appearance
from portrait import head

IMAGE_FILTER='图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)'
WAV_FILTER='WAV 音频 (*.wav)'
STYLE="""
QLabel {color:#254B40;font-size:13px;}
QLabel#note {color:#547268;font-size:12px;}
QLabel#state {color:#547268;font-size:12px;}
QLabel#section {color:#173d35;font-size:14px;font-weight:700;}
QLineEdit,QPlainTextEdit {background:white;color:#173d35;font-size:13px;border:1px solid #B8CCC2;border-radius:8px;padding:6px 9px;}
QLineEdit:focus,QPlainTextEdit:focus {border-color:#20795D;}
QLineEdit:disabled,QPlainTextEdit:disabled {background:#F1F5F2;color:#7f938a;}
QPushButton {min-height:22px;padding:5px 12px;}
QPushButton#soft {background:#DFEFE5;color:#135A45;border:1px solid #CEE4D7;}
QPushButton#soft:hover {background:#C9E9DC;}
QPushButton#soft:disabled {background:#EFF2ED;color:#82958a;}
QPushButton#main {background:#196953;color:white;border-radius:10px;padding:7px 16px;font-weight:700;}
QPushButton#main:hover {background:#0D5446;}
QFrame#row {background:#FFFFFF;border:1px solid #DCE6DE;border-radius:10px;}
QTabWidget::pane {border:1px solid #D6E3DB;border-radius:10px;background:#FBFDFB;top:-1px;}
QTabBar::tab {background:#EAF2ED;color:#45675E;border:1px solid #D6E3DB;border-bottom:none;border-top-left-radius:8px;border-top-right-radius:8px;padding:7px 16px;margin-right:3px;}
QTabBar::tab:selected {background:#FBFDFB;color:#135A45;font-weight:700;}
QListWidget {background:white;border:1px solid #B8CCC2;border-radius:8px;padding:4px;}
QListWidget::item {padding:5px;}
QListWidget::item:selected {background:#D8EEE3;color:#135A45;}
"""

class Editor(QDialog):
    def __init__(self,parent,root,aid,on_change=None,pet=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags()|Qt.WindowStaysOnTopHint)
        self.root=root;self.aid=aid;self.on_change=on_change or (lambda:None);self.pet=pet
        self.rows={};self.pending_voice=None;self.voice_edited=False;self.voice_tab_index=-1
        self.setWindowTitle('角色编辑')
        self.setStyleSheet(STYLE)
        self.setModal(True)
        info=appearance.info(self.root,self.aid)
        if not info:
            self.aid=appearance.DEFAULT;info=appearance.default_info(self.root)
        self.orig_memories=list(info.get('memories') or [])
        outer=QVBoxLayout(self);outer.setContentsMargins(20,16,20,14);outer.setSpacing(9)
        title=QLabel('角色编辑');title.setStyleSheet('font-size:18px;font-weight:700;color:#143f33;')
        outer.addWidget(title)
        top_note=QLabel('角色名、人设、十二张动作图、声线、原著记忆和独立记忆都在这里修改；点“保存修改”后统一生效，独立记忆增删立即保存。')
        top_note.setObjectName('note');top_note.setWordWrap(True);outer.addWidget(top_note)
        self.tabs=QTabWidget();outer.addWidget(self.tabs,1)
        self._build_basic_tab(info)
        self._build_persona_tab(info)
        if self.pet is not None and hasattr(self.pet,'speech'):
            self.voice_tab_index=self.tabs.addTab(self._build_voice_tab(),'声线')
        self._build_memory_tab(info)
        footer=QHBoxLayout();outer.addLayout(footer)
        footer.addStretch()
        self.cancel_btn=QPushButton('取消');self.cancel_btn.setObjectName('soft');self.cancel_btn.setCursor(Qt.PointingHandCursor);self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject);footer.addWidget(self.cancel_btn)
        self.done_btn=QPushButton('保存修改');self.done_btn.setObjectName('main');self.done_btn.setCursor(Qt.PointingHandCursor);self.done_btn.setAutoDefault(False)
        self.done_btn.clicked.connect(self.accept);footer.addWidget(self.done_btn)
        self.refresh()
        if self.voice_tab_index>=0:self.refresh_voice()
        self.resize(540,740)

    # ---------- layout ----------
    def _build_basic_tab(self,info):
        page=QWidget();lay=QVBoxLayout(page);lay.setContentsMargins(12,12,12,10);lay.setSpacing(8)
        name_row=QHBoxLayout();name_row.addWidget(QLabel('角色名'))
        self.name=QLineEdit(info['name']);self.name.setMaxLength(20)
        name_row.addWidget(self.name,1);lay.addLayout(name_row)
        hint=QLabel('名字会自动告诉模型。默认形象按动作单独替换：没替换的动作继续使用内置图片。' if self.aid==appearance.DEFAULT
                    else '没上传的动作图会使用该角色的头像图（正脸）。')
        hint.setText(hint.text()+' 支持 GIF，图片选择后立即生效；名称在点“保存修改”时保存。')
        hint.setObjectName('note');hint.setWordWrap(True);lay.addWidget(hint)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(scroll,1)
        body=QWidget();rows_lay=QVBoxLayout(body);rows_lay.setContentsMargins(0,2,6,2);rows_lay.setSpacing(7)
        scroll.setWidget(body)
        for slot,label in appearance.SLOTS:
            frame=QFrame();frame.setObjectName('row')
            h=QHBoxLayout(frame);h.setContentsMargins(10,6,10,6);h.setSpacing(9)
            preview=QLabel();preview.setFixedSize(40,40);h.addWidget(preview)
            text=QVBoxLayout();text.setSpacing(1)
            text.addWidget(QLabel(label))
            state=QLabel();state.setObjectName('state');text.addWidget(state)
            h.addLayout(text,1)
            pick=QPushButton('选择图片…');pick.setObjectName('soft');pick.setCursor(Qt.PointingHandCursor);pick.setAutoDefault(False)
            pick.clicked.connect(lambda checked=False,s=slot:self.pick(s))
            clear=QPushButton('清除');clear.setObjectName('soft');clear.setCursor(Qt.PointingHandCursor);clear.setAutoDefault(False)
            clear.clicked.connect(lambda checked=False,s=slot:self.clear(s))
            h.addWidget(pick);h.addWidget(clear)
            rows_lay.addWidget(frame)
            self.rows[slot]={'preview':preview,'state':state,'pick':pick,'clear':clear}
        rows_lay.addStretch()
        self.clear_all=QPushButton('恢复全部内置图片' if self.aid==appearance.DEFAULT else '清除全部动作图')
        self.clear_all.setObjectName('soft');self.clear_all.setCursor(Qt.PointingHandCursor);self.clear_all.setAutoDefault(False)
        self.clear_all.clicked.connect(lambda checked=False:self.clear_all_images())
        lay.addWidget(self.clear_all,0,Qt.AlignLeft)
        self.tabs.addTab(page,'形象与图片')

    def _build_persona_tab(self,info):
        page=QWidget();lay=QVBoxLayout(page);lay.setContentsMargins(12,12,12,10);lay.setSpacing(8)
        note=QLabel('人设决定角色的性格和说话风格，名字会自动告诉模型。可留空使用通用人设。')
        note.setObjectName('note');note.setWordWrap(True);lay.addWidget(note)
        self.persona=QPlainTextEdit();self.persona.setPlainText(info.get('persona',''))
        self.persona.setPlaceholderText('例如：性格温和、爱笑，说话慢条斯理，喜欢讲点道理。')
        lay.addWidget(self.persona,1)
        row=QHBoxLayout()
        self.persona_reset=QPushButton('恢复默认人设' if self.aid==appearance.DEFAULT else '清空人设（改用通用人设）')
        self.persona_reset.setObjectName('soft');self.persona_reset.setCursor(Qt.PointingHandCursor);self.persona_reset.setAutoDefault(False)
        self.persona_reset.clicked.connect(self.reset_persona)
        row.addWidget(self.persona_reset);row.addStretch();lay.addLayout(row)
        self.tabs.addTab(page,'人设')

    def _build_voice_tab(self):
        page=QWidget();lay=QVBoxLayout(page);lay.setContentsMargins(12,12,12,10);lay.setSpacing(8)
        self.voice_state=QLabel();self.voice_state.setObjectName('state');self.voice_state.setWordWrap(True);lay.addWidget(self.voice_state)
        row=QHBoxLayout()
        self.voice_pick=QPushButton('选择参考录音…');self.voice_pick.setObjectName('soft');self.voice_pick.setCursor(Qt.PointingHandCursor);self.voice_pick.setAutoDefault(False)
        self.voice_pick.clicked.connect(self.pick_voice)
        self.voice_clear=QPushButton('移除录音');self.voice_clear.setObjectName('soft');self.voice_clear.setCursor(Qt.PointingHandCursor);self.voice_clear.setAutoDefault(False)
        self.voice_clear.clicked.connect(self.clear_voice)
        self.voice_test=QPushButton('试听当前声线');self.voice_test.setObjectName('soft');self.voice_test.setCursor(Qt.PointingHandCursor);self.voice_test.setAutoDefault(False)
        self.voice_test.clicked.connect(self.test_voice)
        row.addWidget(self.voice_pick);row.addWidget(self.voice_clear);row.addWidget(self.voice_test);row.addStretch();lay.addLayout(row)
        lbl=QLabel('参考文本：这段录音里说的准确文字，ZipVoice 会对照文字学习音色');lay.addWidget(lbl)
        self.voice_text=QPlainTextEdit();self.voice_text.setFixedHeight(88)
        self.voice_text.setPlaceholderText('例如：你好呀，我是小周，今天也要开心哦。')
        self.voice_text.textChanged.connect(self._voice_text_changed)
        lay.addWidget(self.voice_text)
        hint=QLabel('选一段该角色说话的录音（wav，约 3~10 秒、吐字清晰、尽量没有背景音乐）；选择后点“保存修改”生效。不选新录音则保持当前声线；修改参考文本后保存也会生效。')
        hint.setObjectName('note');hint.setWordWrap(True);lay.addWidget(hint)
        lay.addStretch()
        return page

    def _build_memory_tab(self,info):
        page=QWidget();lay=QVBoxLayout(page);lay.setContentsMargins(12,12,12,10);lay.setSpacing(8)
        head=QHBoxLayout()
        lbl=QLabel('原著记忆');lbl.setObjectName('section');head.addWidget(lbl)
        self.mem_count=QLabel();self.mem_count.setObjectName('note');head.addWidget(self.mem_count);head.addStretch();lay.addLayout(head)
        mhint=QLabel('每行一条，随角色人设一起生效，只对当前角色有效。' if self.aid!=appearance.DEFAULT else '每行一条，随“桌伴”人设一起生效。默认角色改名或换人设后不再加载原著记忆。')
        mhint.setObjectName('note');mhint.setWordWrap(True);lay.addWidget(mhint)
        self.memories=QPlainTextEdit()
        self.memories.setPlainText('\n'.join(self.orig_memories))
        self.memories.setPlaceholderText('每行一条原著记忆，例如：你是林小满，在江南小镇长大，擅长做桂花糕。')
        self.memories.textChanged.connect(self._update_mem_count)
        lay.addWidget(self.memories,2)
        row=QHBoxLayout()
        self.mem_reset=QPushButton('恢复默认原著记忆' if self.aid==appearance.DEFAULT else '清空原著记忆')
        self.mem_reset.setObjectName('soft');self.mem_reset.setCursor(Qt.PointingHandCursor);self.mem_reset.setAutoDefault(False)
        self.mem_reset.clicked.connect(self.reset_memories)
        row.addWidget(self.mem_reset);row.addStretch();lay.addLayout(row)
        self.note_list=None;self.note_entry=None
        if self.pet is not None and hasattr(self.pet,'notes'):
            self._build_notes(lay)
        self._update_mem_count()
        self.tabs.addTab(page,'记忆')

    def _build_notes(self,lay):
        lbl=QLabel('独立记忆');lbl.setObjectName('section');lay.addWidget(lbl)
        nhint=QLabel('只属于当前角色（按角色和模型分别保存在本机），由你添加；添加/删除立即保存，不会影响原著记忆。')
        nhint.setObjectName('note');nhint.setWordWrap(True);lay.addWidget(nhint)
        self.note_list=QListWidget();self.note_list.setWordWrap(True)
        self.note_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.note_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.note_list.setMaximumHeight(150)
        lay.addWidget(self.note_list,1)
        row=QHBoxLayout()
        self.note_entry=QLineEdit();self.note_entry.setMaxLength(120)
        self.note_entry.setPlaceholderText('添加一条记忆，例如：我喜欢喝乌龙茶')
        self.note_entry.returnPressed.connect(self.add_note)
        self.note_add=QPushButton('添加');self.note_add.setObjectName('soft');self.note_add.setCursor(Qt.PointingHandCursor);self.note_add.setAutoDefault(False)
        self.note_add.clicked.connect(self.add_note)
        row.addWidget(self.note_entry,1);row.addWidget(self.note_add);lay.addLayout(row)
        row2=QHBoxLayout()
        self.note_remove=QPushButton('删除选中');self.note_remove.setObjectName('soft');self.note_remove.setCursor(Qt.PointingHandCursor);self.note_remove.setAutoDefault(False)
        self.note_remove.clicked.connect(self.remove_note)
        row2.addWidget(self.note_remove);row2.addStretch();lay.addLayout(row2)
        self.refresh_notes()

    # ---------- images / persona ----------
    def custom(self):return self.aid!=appearance.DEFAULT

    def refresh(self):
        info=appearance.info(self.root,self.aid)
        if not info:
            self.aid=appearance.DEFAULT;info=appearance.default_info(self.root)
        images=info['images'];fb=self.custom()
        for slot,label in appearance.SLOTS:
            row=self.rows[slot]
            shot_map=dict(images)
            row['preview'].setPixmap(head(38,slot,shot_map,fb))
            has=slot in images
            custom=has and (self.aid!=appearance.DEFAULT or not appearance.is_builtin_default(self.root,slot,images[slot]))
            if self.aid==appearance.DEFAULT:
                row['state'].setText('已替换为自定义图片' if custom else '使用内置图片')
                row['clear'].setEnabled(custom)
            elif slot=='front':
                row['state'].setText('当前头像图')
                row['clear'].setEnabled(False)
            else:
                row['state'].setText('已设置自定义图片' if has else '使用头像图代替')
                row['clear'].setEnabled(has)
            if custom and images[slot].suffix=='.gif':row['state'].setText('自定义 GIF · 循环播放')
            if not has and slot in ('happy','curious','serious','care'):
                row['state'].setText('使用内置表情' if not fb and not images else '沿用对应动作或头像')
        if self.custom():clearable=any(s in images for s,_ in appearance.SLOTS if s!='front')
        else:clearable=any(s in images and not appearance.is_builtin_default(self.root,s,images[s]) for s,_ in appearance.SLOTS)
        self.clear_all.setEnabled(clearable)

    def changed(self):
        self.refresh();self.on_change()

    def pick(self,slot):
        label=dict(appearance.SLOTS).get(slot,slot)
        path,_=QFileDialog.getOpenFileName(self,'选择「%s」的图片'%label,'',IMAGE_FILTER)
        if not path:return
        try:appearance.set_slot(self.root,self.aid,slot,path)
        except Exception:
            QMessageBox.warning(self,'角色编辑','图片无法读取，请换一张 PNG/JPG 图片。');return
        self.changed()

    def clear(self,slot):
        try:appearance.clear_slot(self.root,self.aid,slot)
        except Exception:return
        self.changed()

    def clear_all_images(self):
        appearance.clear_slots(self.root,self.aid);self.changed()

    def reset_persona(self):
        self.persona.setPlainText(appearance.DEFAULT_PERSONA if self.aid==appearance.DEFAULT else '')

    def apply_name(self):
        txt=self.name.text().strip()[:20]
        if not txt:return
        try:
            info=appearance.info(self.root,self.aid)
            if info and txt!=info['name']:
                appearance.rename(self.root,self.aid,txt);self.on_change()
        except Exception:pass

    def apply_persona(self):
        txt=self.persona.toPlainText().strip()[:2000]
        try:
            info=appearance.info(self.root,self.aid)
            if info and txt!=(info.get('persona') or ''):
                appearance.set_persona(self.root,self.aid,txt);self.on_change()
        except Exception:pass

    # ---------- memories ----------
    def _update_mem_count(self):
        if hasattr(self,'mem_count') and self.mem_count is not None:
            n=len([x for x in self.memories.toPlainText().split('\n') if x.strip()])
            self.mem_count.setText('（%d 条）'%n)

    def reset_memories(self):
        self.memories.setPlainText('\n'.join(appearance.DEFAULT_MEMORIES) if self.aid==appearance.DEFAULT else '')

    def apply_memories(self):
        items=appearance._clean_memories(self.memories.toPlainText().replace('\r\n','\n').split('\n'))
        if items==self.orig_memories:return
        try:
            saved=appearance.set_memories(self.root,self.aid,items)
        except Exception:
            QMessageBox.warning(self,'记忆','原著记忆保存失败，原有内容已保留。');return
        self.orig_memories=list(saved)
        if self.memories.toPlainText().strip()!='\n'.join(saved).strip():
            self.memories.blockSignals(True);self.memories.setPlainText('\n'.join(saved));self.memories.blockSignals(False)
            self._update_mem_count()
        self.on_change()

    def refresh_notes(self):
        if not getattr(self,'note_list',None) or self.pet is None:return
        self.note_list.clear()
        self.note_list.addItems(self.pet.notes.get(self.pet.scope()))

    def _save_notes(self,items):
        try:
            self.pet.notes.put(self.pet.scope(),items)
            return True
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,'独立记忆',str(exc) or '保存失败，原有记忆已保留。')
            self.refresh_notes();return False

    def add_note(self):
        if not getattr(self,'note_entry',None):return
        s=self.note_entry.text().strip()
        if not s:return
        items=[self.note_list.item(i).text() for i in range(self.note_list.count())]
        if s in items:self.note_entry.clear();return
        if len(items)>=20:
            QMessageBox.information(self,'独立记忆','已经有 20 条，请先删除一条。');return
        items.append(s)
        if self._save_notes(items):
            self.note_list.addItem(s);self.note_list.scrollToBottom();self.note_entry.clear()

    def remove_note(self):
        if not getattr(self,'note_list',None):return
        items=[self.note_list.item(i).text() for i in range(self.note_list.count())]
        selected={self.note_list.row(x) for x in self.note_list.selectedItems()}
        remaining=[t for i,t in enumerate(items) if i not in selected]
        if len(remaining)==len(items):return
        if self._save_notes(remaining):self.refresh_notes()

    # ---------- voice ----------
    def _voice_text_changed(self):
        self.voice_edited=True

    def refresh_voice(self):
        if getattr(self,'voice_text',None) is None or self.pet is None:return
        sp=self.pet.speech;aid=self.aid
        self.voice_text.blockSignals(True)
        try:
            custom=sp.has_voice(aid)
            has_any=sp.voice_path(aid)[1] is not None
            if self.pending_voice:
                state='已选择录音：%s（点“保存修改”后转码生效）'%Path(self.pending_voice).name
            elif aid!='default' and custom:
                state='已设置专属克隆声线（参考文本 %d 字）；更换录音点“选择参考录音…”，不选则保持原样。'%len(sp.voice_text(aid))
            elif aid!='default':
                state='未设置专属声线' + ('，朗读时沿用默认声线。' if has_any else '，当前还没有可用的参考录音。') + ' 选择一段该角色的录音即可替换。'
            else:
                state=('默认声线（参考文本 %d 字）'%len(sp.voice_text(aid))) if custom else '还没有参考录音，请选择一段 3~10 秒的 WAV。'
            self.voice_state.setText(state)
            enabled=bool(self.pending_voice) or (custom and (aid=='default' or aid!='default'))
            self.voice_text.setEnabled(enabled)
            if self.pending_voice or custom:
                if not self.voice_edited or (self.pending_voice and not self.voice_text.toPlainText().strip()):
                    cur=sp.voice_text(aid) if not self.pending_voice else ''
                    if cur or not self.pending_voice:self.voice_text.setPlainText(cur)
            elif not self.voice_edited:
                self.voice_text.setPlainText('')
            self.voice_clear.setEnabled(aid!='default' and (custom or bool(self.pending_voice)))
            self.voice_test.setEnabled(has_any or bool(self.pending_voice))
        finally:
            self.voice_text.blockSignals(False)

    def pick_voice(self):
        if self.pet is None:return
        name=appearance.info(self.root,self.aid)
        name=name['name'] if name else '当前角色'
        path,_=QFileDialog.getOpenFileName(self,'选择「%s」的参考录音（3~10 秒清晰人声）'%name,'',WAV_FILTER)
        if not path:return
        self.pending_voice=path
        self.refresh_voice()
        self.voice_text.setFocus()

    def clear_voice(self):
        if self.pet is None or self.aid=='default':return
        sp=self.pet.speech
        if not self.pending_voice and not sp.has_voice(self.aid):return
        name=appearance.info(self.root,self.aid)
        name=name['name'] if name else '当前角色'
        if not QMessageBox.question(self,'移除录音','移除「%s」的专属克隆声线？移除后朗读时会改用默认声线。'%name,
                                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:return
        self.pending_voice=None
        try:sp.clear_voice(self.aid)
        except Exception as exc:
            QMessageBox.warning(self,'角色编辑',str(exc) or '移除录音失败。');return
        self.voice_edited=False
        self.refresh_voice()
        self.on_change()

    def test_voice(self):
        if self.pet is None:return
        info=appearance.info(self.root,self.aid)
        name=info['name'] if info else '桌伴'
        try:
            sp=self.pet.speech
            if self.pending_voice:
                tmp=sp.voices_dir/('_preview_'+self.aid+'.wav')
                sp.voices_dir.mkdir(parents=True,exist_ok=True)
                import shutil
                shutil.copyfile(self.pending_voice,str(tmp))
                txt=self.voice_text.toPlainText().strip()
                if not txt:
                    QMessageBox.information(self,'试听','请先填写这段录音里说的准确文字，再试听。');return
                tmp_txt=sp.voices_dir/('_preview_'+self.aid+'.txt');tmp_txt.write_text(txt,'utf8')
                # 试听新录音：临时保存为该角色声线并让朗读队列使用
                sp.set_voice_files(self.aid,self.pending_voice,txt)
                self.pending_voice=None
            sp.speak('你好，我是%s，很高兴陪你。'%name,self.aid)
            self.refresh_voice()
        except Exception as exc:
            QMessageBox.warning(self,'试听',str(exc) or '试听失败。')

    def apply_voice(self):
        if self.pet is None or getattr(self,'voice_text',None) is None:return
        sp=self.pet.speech;aid=self.aid
        try:
            if self.pending_voice:
                txt=self.voice_text.toPlainText().strip()
                if not txt:
                    raise ValueError('请填写参考录音里说的准确文字。')
                sp.set_voice_files(aid,self.pending_voice,txt)
                self.pending_voice=None
                self.refresh_voice();self.on_change();return
            if not self.voice_text.isEnabled():return
            txt=self.voice_text.toPlainText().strip()
            if not txt:return
            if sp.has_voice(aid) and txt!=sp.voice_text(aid):
                sp.set_voice_text(aid,txt)
                self.on_change()
        except Exception as exc:
            QMessageBox.warning(self,'角色编辑',str(exc) or '无法读取这份录音。')

    def done(self,result):
        if result==QDialog.Accepted:
            if self.pending_voice and self.voice_tab_index>=0 and not self.voice_text.toPlainText().strip():
                QMessageBox.warning(self,'角色编辑','请填写这段参考录音里说的准确文字。')
                self.tabs.setCurrentIndex(self.voice_tab_index)
                return
            self.apply_name()
            self.apply_persona()
            self.apply_memories()
            self.apply_voice()
        super().done(result)
