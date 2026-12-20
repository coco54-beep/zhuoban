# -*- coding: utf-8 -*-
"""桌伴读书：打开 TXT，从某个字开始读，按字记住进度。

进度按文件内容分节：文本被 scrub 成只保留可读字符（去掉空行、首尾空白），
所以进度不会因为换行风格、BOM 或末尾空白而漂移；文件内容变了则视为新书。
朗读复用 speech.Speaker 的 ZipVoice 声线与润色流程。
"""
import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QMessageBox, QFileDialog, QListWidget,
                             QLineEdit, QWidget, QFrame, QSplitter, QCheckBox)

import speech

TXT_FILTER = 'TXT 文本 (*.txt)'
MAX_BYTES = 20 * 1024 * 1024
BLOCK = 600  # 每次交给朗读的段落上限（字）


def state_dir():
    """Same folder as pet.SETTINGS/avatars (brain.HERE: %LOCALAPPDATA%\\Zhuoban,
    portable data\\, or the --verify-runtime temp folder)."""
    import brain
    return Path(brain.HERE)


# ---------------- 文本解析 ----------------
def decode_text(raw):
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    for enc in ('utf-8-sig', 'gb18030', 'utf-16', 'utf-16-le', 'utf-16-be'):
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if '\ufffd' not in text:
            return text
    return raw.decode('utf-8', 'ignore')


def normalize_text(text):
    return text.replace('\r\n', '\n').replace('\r', '\n')


def scrub(text):
    """Extractive reading text: each line stripped, blank lines dropped, joined by one newline."""
    return '\n'.join(line.strip() for line in normalize_text(text).split('\n') if line.strip())


def fingerprint(content):
    return hashlib.sha1(content.encode('utf-8', 'ignore')).hexdigest()


def load_txt(path):
    raw = Path(path).read_bytes()
    if not raw:
        raise ValueError('这个文件是空的。')
    if len(raw) > MAX_BYTES:
        raise ValueError('文件太大（超过 20MB），请换一个小一点的 TXT。')
    text = decode_text(raw)
    content = scrub(text)
    if not content:
        raise ValueError('这个文件里没有可以朗读的文字。')
    return content, fingerprint(content)


def book_end(content, start, end):
    """Keep offsets in the original book. A dot between digits is not a stop."""
    limit = min(len(content), end, start + 64)
    cut = None

    def finish(stop):
        return start + speech.natural_spoken_cut(content[start:stop])

    for i in range(start, limit):
        ch = content[i]
        if ch == '\n':
            return finish(i)
        dot = ch == '.' and (i + 1 >= end or i + 1 >= len(content)
                             or not re.match(r'[a-zA-Z0-9]', content[i+1])
                             or (i > start and '\u4e00' <= content[i-1] <= '\u9fff'))
        if ch in '。！？!?；;…' or dot:
            j = i + 1
            while j < limit and content[j] in '。！？!?；;…."”’」』）)':
                j += 1
            return finish(j)
        if ch in '，,、：: ' and i >= start + 23 and not (ch in ',:：' and content[i-1].isdigit() and i+1<end and content[i+1].isdigit()):
            cut = i + 1
    if limit < min(len(content), end) and content[limit] != '\n':
        if cut:
            return finish(cut)
        if content[limit].isascii() and content[limit].isalnum():
            j = limit
            while j > start and content[j-1].isascii() and content[j-1].isalnum():
                j -= 1
            if j > start:
                return finish(j)
        if content[limit] in '。！？!?；;….,，':
            return finish(limit - 8)
    return finish(limit)


def sentence_spans(content, start, end):
    spans = []
    end = min(end, len(content))
    while start < end:
        if content[start].isspace():
            start += 1
            continue
        stop = book_end(content, start, end)
        spans.append((start, stop))
        start = stop
    return spans


def book_text(text):
    text = re.sub(r'(?<=[\u4e00-\u9fff])\.(?!\.)', '。', text)
    return re.sub(r'(?<!\d)(0\d|[89]\d)年(?=初|底|春|夏|秋|冬|的[\u4e00-\u9fff]|\d{1,2}月)',
                  lambda m: ''.join('零一二三四五六七八九'[int(c)] for c in m[1]) + '年', text)


def next_block(content, pos, size=BLOCK):
    """Return (start, end) for the next spoken block at/after pos; end <= len(content)."""
    n = len(content)
    if pos < 0:
        pos = 0
    if pos >= n:
        return (n, n)
    end = min(n, pos + size)
    if end < n:
        # Prefer a paragraph break, then a sentence end, within the block.
        cut = content.rfind('\n', pos + size // 2, end)
        if cut < 0:
            for k in range(end, pos + size // 2, -1):
                if content[k - 1] in '。！？!?；;…':
                    cut = k
                    break
        if cut > pos:
            end = cut
    # Trim leading blank/gap characters from the block start, advancing pos.
    while pos < end and content[pos] in '\n \t\u3000':
        pos += 1
    return pos, end


def find_next(content, needle, pos, max_len=200):
    if not needle:
        return -1
    idx = content.find(needle, max(0, pos))
    return idx if 0 <= idx and len(needle) <= max_len else -1


# ---------------- 进度存储 ----------------
class Progress:
    """One book at a time: path / fingerprint / char position / bookmarks list."""

    def __init__(self, path=None):
        self.path = Path(path) if path else state_dir() / 'reader.json'
        self.data = {'file': '', 'fp': '', 'pos': 0, 'bookmarks': []}
        self.total = 0
        self._load()

    def _load(self):
        for candidate in (self.path, self.path.with_suffix('.tmp')):
            try:
                raw = json.loads(candidate.read_text('utf8'))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(raw, dict) and isinstance(raw.get('file'), str):
                self.data = {'file': raw.get('file', ''), 'fp': raw.get('fp', ''),
                             'pos': int(raw.get('pos', 0) or 0),
                             'bookmarks': [b for b in raw.get('bookmarks', [])
                                           if isinstance(b, dict) and isinstance(b.get('pos'), int)
                                           and isinstance(b.get('label'), str)][:50]}
                break

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding='utf8')
            tmp.replace(self.path)
        except OSError:
            pass

    def open(self, content, fp, file_path):
        same = bool(self.data.get('fp')) and self.data.get('fp') == fp
        if not same:
            self.data = {'file': str(file_path), 'fp': fp, 'pos': 0, 'bookmarks': []}
        else:
            self.data['file'] = str(file_path)
        pos = max(0, min(int(self.data.get('pos', 0)), len(content)))
        self.data['pos'] = pos
        self.total = len(content)
        self.save()
        return pos

    def set_pos(self, pos):
        self.data['pos'] = max(0, int(pos))
        self.save()

    def pos(self):
        return int(self.data.get('pos', 0))

    def bookmarks(self):
        return list(self.data.get('bookmarks', []))

    def add_bookmark(self, pos, label):
        items = [b for b in self.bookmarks() if b['pos'] != pos]
        items.append({'pos': int(pos), 'label': label[:60]})
        items.sort(key=lambda b: b['pos'])
        self.data['bookmarks'] = items[-50:]
        self.save()

    def remove_bookmark(self, pos):
        self.data['bookmarks'] = [b for b in self.bookmarks() if b['pos'] != pos]
        self.save()


# ---------------- 读书朗读 ----------------
class BookSpeaker:
    """Synthesize one sentence at a time with the speaker's ZipVoice voice.

    Synthesis runs on a worker thread and posts (token, result, error) into a
    thread-safe queue; the window polls the queue from its QTimer on the Qt
    thread (synthesize -> play -> wait) and reuses Speaker.stop/_sound_start/
    _sound_stop so an answer and a book read never play over each other.
    Progress is published only after a sentence has been fully played, so the
    saved position is always just past the last sentence actually heard.
    """

    def __init__(self, speaker):
        self.speaker = speaker
        self.results = queue.Queue()
        self._token = 0
        self._lock = threading.Lock()

    def invalidate(self):
        with self._lock:
            self._token += 1

    def synthesize(self, text, aid):
        """Start a background synthesis for one sentence; result goes to self.results."""
        with self._lock:
            self._token += 1
            token = self._token
        sp = self.speaker

        def work():
            try:
                tts = sp._ensure_engine()
                ref = sp._reference(aid)
                arr, sr = sp._generate(tts, book_text(text), ref)
                self.results.put((token, (arr, sr), None))
            except Exception as exc:
                self.results.put((token, None, str(exc) or '朗读失败，请检查声线设置。'))

        threading.Thread(target=work, daemon=True, name='zhuoban-reader').start()
        return token


def boundary_gap(content, s_end, text):
    """Pause in seconds after a sentence: a little longer at paragraph ends."""
    tail = text.rstrip('”’」』）》" ')
    para = content[s_end:s_end + 1] == '\n'
    if tail.endswith(('。', '.', '！', '？', '!', '?', '…')):
        return .5 if para else .42
    if tail.endswith(('；', ';', '：', ':')):
        return .32 if para else .28
    if tail.endswith(('，', ',', '、')):
        return .5 if para else .16
    return .5 if para else 0.0


# ---------------- 窗口 ----------------
STYLE = """
QDialog {background:#F6FAF7;}
QPlainTextEdit,QListWidget,QLineEdit {background:white;color:#173d35;font-size:13px;border:1px solid #B8CCC2;border-radius:8px;padding:5px;}
QLineEdit:focus,QPlainTextEdit:focus {border-color:#20795D;}
QPlainTextEdit:disabled,QLineEdit:disabled {background:#F1F5F2;color:#7f938a;}
QLabel#title {font-size:17px;font-weight:700;color:#143f33;}
QLabel#state {color:#547268;font-size:12px;}
QLabel#section {color:#173d35;font-size:13px;font-weight:700;}
QPushButton {min-height:22px;padding:5px 12px;}
QPushButton#soft {background:#DFEFE5;color:#135A45;border:1px solid #CEE4D7;}
QPushButton#soft:hover {background:#C9E9DC;}
QPushButton#soft:disabled {background:#EFF2ED;color:#82958a;}
QPushButton#main {background:#196953;color:white;border-radius:10px;padding:6px 16px;font-weight:700;}
QPushButton#main:hover {background:#0D5446;}
QListWidget::item {padding:4px;}
QListWidget::item:selected {background:#D8EEE3;color:#135A45;}
"""


class ReaderWindow(QDialog):
    """选 TXT → 从某个字开始 / 继续上次 / 节选读书，进度自动保存。"""

    def __init__(self, pet, path=None, content=None):
        parent = pet.dialog_parent() if hasattr(pet, 'dialog_parent') else None
        super().__init__(parent)
        self.pet = pet
        self.speaker = getattr(pet, 'speech', None)
        self.book_path = ''
        self.book_label = ''
        self.saved_visible = 0
        # reading state (all on the Qt thread)
        self.reader = BookSpeaker(self.speaker) if self.speaker is not None else None
        self._busy = False          # a book is playing (synthesizing or sounding)
        self._gen = 0               # bumps whenever playback stops or jumps
        self._aid = getattr(self.speaker, 'avatar', 'default') or 'default'
        self._idx = 0               # next sentence start (content index)
        self._end = 0               # limit for this run (len(content))
        self._token = 0             # synthesis token awaiting its result
        self._pending_token = None  # token that belongs to the current run
        self._pending = None        # dict(s_start, s_end, text)
        self._play_pending = None   # sentence currently sounding
        self._play_path = None
        self._play_started = 0.0
        self._play_dur = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._tick)
        self._synth_timer = QTimer(self)
        self._synth_timer.setInterval(25)
        self._synth_timer.timeout.connect(self._poll_synth)
        self.content = ''
        self.fp = ''
        self.highlight_start = -1
        self.highlight_end = -1
        self._saved_visible = 0
        base = getattr(pet, 'avatar_dir', None)
        pdir = (base.parent if base is not None else state_dir())
        self.progress = Progress(pdir / 'reader.json')
        self.setWindowTitle('读书')
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE)
        self.setModal(False)
        self._build()
        if path:
            self.load_file(path)
        elif content is not None:
            self._set_book(content, '（节选自粘贴文本）', '')
        else:
            self._refresh_saved_view()

    # ---------- layout ----------
    def contextMenuEvent(self, event):
        # 模型窗口，不处理右键菜单（避免关闭窗口或误触发）。
        event.accept()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 12)
        outer.setSpacing(7)
        title = QLabel('读书'); title.setObjectName('title'); outer.addWidget(title)
        note = QLabel('选择 TXT 文件后可从任意字开始读；朗读时自动保存进度，下次可继续。建议使用兼容 UTF-8 的文本，大文件最多 20MB。')
        note.setObjectName('state'); note.setWordWrap(True); outer.addWidget(note)
        # book bar
        bar = QHBoxLayout()
        self.file_label = QLabel('还没有打开书'); self.file_label.setObjectName('section')
        self.file_label.setWordWrap(False)
        bar.addWidget(self.file_label, 1)
        self.open_btn = QPushButton('选择 TXT…'); self.open_btn.setObjectName('soft')
        self.open_btn.setCursor(Qt.PointingHandCursor); self.open_btn.setAutoDefault(False)
        self.open_btn.clicked.connect(self.pick_file)
        bar.addWidget(self.open_btn)
        outer.addLayout(bar)
        # saved list
        sav = QLabel('上次读到的书（点一行继续）'); sav.setObjectName('section'); outer.addWidget(sav)
        self.saved_list = QListWidget(); self.saved_list.setMaximumHeight(84)
        self.saved_list.itemClicked.connect(self._pick_saved)
        outer.addWidget(self.saved_list)
        # current book info
        self.info = QLabel(''); self.info.setObjectName('state'); self.info.setWordWrap(True); outer.addWidget(self.info)
        tease = QHBoxLayout()
        tease.addWidget(QLabel('从这个字开始：'))
        self.start_entry = QLineEdit(); self.start_entry.setMaxLength(200)
        self.start_entry.setPlaceholderText('粘贴一句话或一个词，留空表示从头/上次位置开始')
        self.start_entry.returnPressed.connect(self.start_from_text)
        tease.addWidget(self.start_entry, 1)
        self.start_btn = QPushButton('从此处读'); self.start_btn.setObjectName('soft')
        self.start_btn.setCursor(Qt.PointingHandCursor); self.start_btn.setAutoDefault(False)
        self.start_btn.clicked.connect(self.start_from_text)
        tease.addWidget(self.start_btn)
        self.continue_btn = QPushButton('继续上次'); self.continue_btn.setObjectName('main')
        self.continue_btn.setCursor(Qt.PointingHandCursor); self.continue_btn.setAutoDefault(False)
        self.continue_btn.clicked.connect(self.continue_read)
        tease.addWidget(self.continue_btn)
        outer.addLayout(tease)
        # text area
        self.text = QPlainTextEdit(); self.text.setReadOnly(True); self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.text.setPlaceholderText('打开的书会显示在这里。')
        outer.addWidget(self.text, 1)
        # bookmark row
        bm = QHBoxLayout()
        bm.addWidget(QLabel('书签 / 跳转：跳到第'))
        self.jump_entry = QLineEdit(); self.jump_entry.setMaximumWidth(90)
        self.jump_entry.setPlaceholderText('字位置')
        self.jump_entry.setToolTip('输入字序号（从 1 开始），点“跳转”从该字开始读')
        bm.addWidget(self.jump_entry)
        bm.addWidget(QLabel('个字'))
        self.jump_btn = QPushButton('跳转'); self.jump_btn.setObjectName('soft')
        self.jump_btn.setCursor(Qt.PointingHandCursor); self.jump_btn.setAutoDefault(False)
        self.jump_btn.clicked.connect(self.jump)
        bm.addWidget(self.jump_btn)
        self.bm_btn = QPushButton('在当前位置加书签'); self.bm_btn.setObjectName('soft')
        self.bm_btn.setCursor(Qt.PointingHandCursor); self.bm_btn.setAutoDefault(False)
        self.bm_btn.clicked.connect(self.add_bookmark)
        bm.addWidget(self.bm_btn)
        bm.addStretch()
        outer.addLayout(bm)
        bmr = QHBoxLayout()
        self.bm_list = QListWidget(); self.bm_list.setMaximumHeight(64)
        self.bm_list.itemClicked.connect(self._pick_bookmark)
        bmr.addWidget(self.bm_list, 1)
        self.bm_del = QPushButton('删除书签'); self.bm_del.setObjectName('soft')
        self.bm_del.setCursor(Qt.PointingHandCursor); self.bm_del.setAutoDefault(False)
        self.bm_del.clicked.connect(self.remove_bookmark)
        bmr.addWidget(self.bm_del)
        outer.addLayout(bmr)
        # status + buttons
        self.state_label = QLabel(''); self.state_label.setObjectName('state'); self.state_label.setWordWrap(True)
        outer.addWidget(self.state_label)
        foot = QHBoxLayout()
        self.stop_btn = QPushButton('停止朗读'); self.stop_btn.setObjectName('soft')
        self.stop_btn.setCursor(Qt.PointingHandCursor); self.stop_btn.setAutoDefault(False)
        self.stop_btn.clicked.connect(self.stop_read)
        foot.addWidget(self.stop_btn)
        foot.addStretch()
        self.close_btn = QPushButton('关闭'); self.close_btn.setObjectName('soft')
        self.close_btn.setCursor(Qt.PointingHandCursor); self.close_btn.setAutoDefault(False)
        self.close_btn.clicked.connect(self.close)
        foot.addWidget(self.close_btn)
        outer.addLayout(foot)
        self.resize(620, 640)
        self._update_controls()

    # ---------- book loading ----------
    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择 TXT 文本', '', TXT_FILTER + ';;所有文件 (*)')
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            content, fp = load_txt(path)
        except Exception as exc:
            QMessageBox.warning(self, '读书', str(exc) or '无法读取这个文件。')
            return False
        return self._set_book(content, Path(path).name, path, fp)

    def _set_book(self, content, label, path, fp=None):
        self.stop_read(quiet=True)
        self.content = content
        self.fp = fp or fingerprint(content)
        self.book_path = path or ''
        self.book_label = label
        pos = self.progress.open(content, self.fp, self.book_path or label)
        self.text.setPlainText(content)
        self.highlight(pos, pos)
        self.start_entry.clear()
        self.jump_entry.clear()
        self._refresh_saved_view()
        self._refresh_bookmarks()
        self._update_info(pos)
        self._update_controls()
        return True

    def _update_info(self, pos=None):
        if not self.content:
            self.info.setText('还没有打开书。点“选择 TXT…”打开文本。')
            return
        if pos is None:
            pos = self.progress.pos()
        total = len(self.content)
        pos = max(0, min(pos, total))
        if pos >= total:
            self.info.setText('%s · 共 %d 字 · 已到结尾（点“继续上次”会从头重读）' % (self.book_label, total))
        else:
            self.info.setText('%s · 共 %d 字 · 已读 %d 字（第 %d 字起继续）' % (self.book_label, total, pos, pos + 1))

    def _refresh_saved_view(self):
        self.saved_list.clear()
        f = self.progress.data.get('file') or ''
        if f and Path(f).is_file():
            self.saved_list.addItem('上次：%s（进度 %d 字）' % (Path(f).name, self.progress.pos()))
        else:
            self.saved_list.addItem('（还没有读过的书）')
        self.saved_list.setEnabled(bool(f and Path(f).is_file()))

    def _pick_saved(self, item):
        f = self.progress.data.get('file') or ''
        if f and Path(f).is_file():
            self.load_file(f)

    def _refresh_bookmarks(self):
        self.bm_list.clear()
        for b in self.progress.bookmarks():
            self.bm_list.addItem('第 %d 字  %s' % (b['pos'] + 1, b['label'][:24]))
            self.bm_list.item(self.bm_list.count() - 1).setData(Qt.UserRole, b['pos'])

    def _pick_bookmark(self, item):
        pos = item.data(Qt.UserRole)
        if pos is None:
            return
        self.start_from(pos)

    def remove_bookmark(self):
        item = self.bm_list.currentItem()
        if item is None:
            self.state_label.setText('先选中要删除的书签。')
            return
        pos = item.data(Qt.UserRole)
        if pos is None:
            return
        self.progress.remove_bookmark(pos)
        self._refresh_bookmarks()
        self._update_controls()
        self.state_label.setText('已删除书签。')

    # ---------- controls ----------
    def _update_controls(self):
        has = bool(self.content)
        for w in (self.start_btn, self.continue_btn, self.jump_btn, self.bm_btn,
                  self.start_entry, self.jump_entry, self.text):
            w.setEnabled(has)
        self.bm_del.setEnabled(has and bool(self.progress.bookmarks()))
        self.bm_list.setEnabled(has and bool(self.progress.bookmarks()))
        total = len(self.content)
        self.continue_btn.setText('继续上次' if total and self.progress.pos() < total else '从头/重读')
        self.stop_btn.setEnabled(self._busy)

    def highlight(self, start, end):
        """Select content[start:end] in the text view and keep it in view."""
        self.highlight_start, self.highlight_end = start, end
        self.text.setReadOnly(True)  # 避免 setTextCursor 把编辑光标挪到选区内
        cursor = self.text.textCursor()
        cursor.setPosition(max(0, min(start, len(self.content))))
        cursor.setPosition(max(0, min(end, len(self.content))), cursor.KeepAnchor)
        self.text.setTextCursor(cursor)
        self.text.ensureCursorVisible()

    # ---------- reading actions ----------
    def start_from_text(self):
        if not self.content:
            return
        needle = self.start_entry.text().strip()
        if not needle:
            pos = self.progress.pos()
            if pos >= len(self.content):
                self.state_label.setText('已到结尾，请重新打开或点“继续上次”从头读。')
                return
            self.start_from(pos)
            return
        found = find_next(self.content, needle, 0)
        if found < 0:
            if len(needle) > 200:
                self.state_label.setText('起始文字太长（最多 200 字），请粘贴句首的一小段。')
            else:
                self.state_label.setText('没有在这本书里找到这段文字。')
            return
        self.start_from(found)

    def continue_read(self):
        if not self.content:
            return
        pos = self.progress.pos()
        if pos >= len(self.content):
            pos = 0
        self.start_from(pos)

    def jump(self):
        if not self.content:
            return
        raw = self.jump_entry.text().strip()
        if not raw.isdigit():
            self.state_label.setText('请输入字序号（从 1 开始的数字）。')
            return
        index = int(raw) - 1
        if index < 0 or index >= len(self.content):
            self.state_label.setText('序号超出范围：这本书共 %d 字。' % len(self.content))
            return
        self.start_from(index)

    def add_bookmark(self):
        if not self.content:
            return
        pos = self.progress.pos()
        if pos >= len(self.content):
            self.state_label.setText('已经读到结尾，没有可加书签的位置。')
            return
        snippet = self.content[pos:pos + 20].replace('\n', ' ')
        self.progress.add_bookmark(pos, snippet)
        self._refresh_bookmarks()
        self._update_controls()
        self.state_label.setText('已加书签：第 %d 字。' % (pos + 1))

    def start_from(self, pos, end=None):
        """Start reading at character offset pos (0-based) up to end (default: end of book)."""
        total = len(self.content)
        if not self.content or self.reader is None or total == 0:
            return
        pos = max(0, min(int(pos), total))
        if pos >= total:
            return
        end = total if end is None else max(pos, min(int(end), total))
        self.stop_read(quiet=True)
        self._gen += 1
        gen = self._gen
        self._aid = getattr(self.speaker, 'avatar', 'default') or 'default'
        self._idx = pos
        self._end = end
        self._pending = None
        self._busy = True
        self.progress.set_pos(pos)
        self.highlight(pos, pos)
        self._update_info(pos)
        self.saved_visible = pos
        self.stop_btn.setEnabled(True)
        self._advance(gen)

    def _advance(self, gen):
        """Find the next sentence at/after self._idx and start synthesizing it."""
        if gen != self._gen:
            return
        content = self.content
        while True:
            if self._idx >= self._end or self._idx >= len(content):
                self._finish(gen)
                return
            # skip blank characters between sentences
            while self._idx < self._end and content[self._idx] in '\n \t\u3000':
                self._idx += 1
            if self._idx >= self._end:
                self._finish(gen)
                return
            s_start, s_end = self._sentence_at(self._idx)
            text = content[s_start:s_end].strip()
            if not re.search(r'[\u4e00-\u9fffA-Za-z0-9]', speech.for_speech(book_text(text))):
                self._idx = max(s_end, s_start + 1)
                continue
            self._idx = s_end
            self._speak(gen, s_start, s_end, text)
            return

    def _sentence_at(self, start):
        return start, book_end(self.content, start, self._end)

    def _speak(self, gen, s_start, s_end, text):
        self._pending = {'s_start': s_start, 's_end': s_end, 'text': text}
        self.state_label.setText('正在生成语音…')
        self._token = self.reader.synthesize(text, self._aid)
        self._pending_token = self._token
        if not self._synth_timer.isActive():
            self._synth_timer.start()

    def _poll_synth(self):
        """Pull finished synthesis results posted by the worker thread (Qt thread)."""
        r = self.reader
        if r is None:
            self._synth_timer.stop()
            return
        try:
            while True:
                token, result, error = r.results.get_nowait()
                self._on_produced(token, result, error)
        except queue.Empty:
            pass
        if self._play_path is not None or not self._busy or self._pending is None:
            if self._play_path is None or not self._busy:
                self._synth_timer.stop()

    def _on_produced(self, token, result, error):
        # Ignore stale syntheses (after stop / jump) and anything arriving while
        # the previous sentence is still sounding.
        if token != getattr(self, '_pending_token', None) or not self._busy or self._play_path is not None:
            return
        gen = self._gen
        if error is not None or result is None:
            self._busy = False
            self._pending = None
            self._pending_token = None
            self._synth_timer.stop()
            self.stop_btn.setEnabled(False)
            if self.content:
                self.highlight(self.progress.pos(), self.progress.pos())
                self._update_info(self.progress.pos())
            self.state_label.setText(error or '朗读失败，请检查声线设置。')
            self._sync_chat()
            return
        arr, sr = result
        pend = self._pending
        if pend is None:
            return
        text = pend['text']
        gap = boundary_gap(self.content, pend['s_end'], text)
        if arr is None or len(arr) == 0:
            self._on_produced(token, None, '没有生成有效语音，已保留当前进度。')
            return
        sp = self.speaker
        sp.tmp_dir.mkdir(parents=True, exist_ok=True)
        path = sp.tmp_dir / ('reader_%d_%d.wav' % (gen, int(time.time() * 1000)))
        sp._write_wav(arr, sr, path)
        self._play_path = path
        self._play_dur = max(0.05, len(arr) / float(sr) + gap)
        self._play_started = time.monotonic()
        if not sp._sound_start(path):
            self._drop_play_wav()
            self._on_produced(token, None, '播放失败，已保留当前进度，请检查声音输出。')
            return
        self._play_pending = pend
        self._synth_timer.stop()
        tail = text if len(text) <= 24 else text[:24] + '…'
        total = len(self.content)
        self.state_label.setText('正在朗读 · %s  （已读 %d / %d 字）' % (tail, pend['s_start'], total))
        self.timer.start()

    def _tick(self):
        if not self._busy or self._play_path is None:
            if not self._busy:
                self.timer.stop()
            return
        if time.monotonic() - self._play_started < self._play_dur:
            return
        # sentence finished playing
        self.timer.stop()
        self._drop_play_wav()
        gen = self._gen
        pend = self._play_pending
        self._play_pending = None
        self._after_played(gen, pend, self._play_dur)

    def _after_played(self, gen, pend, _dur):
        if gen != self._gen or pend is None:
            return
        self._pending = None
        # publish progress after the sentence was heard
        self._idx = pend['s_end']
        self.progress.set_pos(pend['s_end'])
        self.highlight(pend['s_end'], pend['s_end'])
        self._update_info(pend['s_end'])
        self.saved_visible = pend['s_end']
        self._advance(gen)

    def _drop_play_wav(self):
        path = self._play_path
        self._play_path = None
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass

    def _finish(self, gen):
        if gen != self._gen:
            return
        self.timer.stop()
        self._synth_timer.stop()
        self._drop_play_wav()
        self._busy = False
        self._pending = None
        self._pending_token = None
        self._play_pending = None
        if self.speaker is not None:
            try:self.speaker._sound_stop()
            except Exception:pass
        self.reader.invalidate()
        self.progress.save()
        self.stop_btn.setEnabled(False)
        if self.content:
            self.highlight(self.progress.pos(), self.progress.pos())
            self._update_info(self.progress.pos())
        if self.content and self.progress.pos() >= len(self.content):
            self.state_label.setText('朗读结束。')
        else:
            self.state_label.setText('已停止，进度已保存。')
        self._sync_chat()

    def _sync_chat(self):
        if self.pet is not None and hasattr(self.pet, 'chat'):
            try:self.pet.chat.sync()
            except Exception:pass

    def stop_read(self, quiet=False):
        was = self._busy
        self._gen += 1
        self._busy = False
        self.timer.stop()
        self._synth_timer.stop()
        self._pending = None
        self._pending_token = None
        self._play_pending = None
        if self.reader is not None:
            self.reader.invalidate()
        if self.speaker is not None:
            try:self.speaker._sound_stop()
            except Exception:pass
        self._drop_play_wav()
        self.progress.save()
        self.stop_btn.setEnabled(False)
        if was and not quiet and self.content:
            self.state_label.setText('已停止，进度已保存。')
            self._sync_chat()

    def reject(self):
        self.stop_read()
        self.progress.save()
        super().reject()

    def closeEvent(self, event):
        self.stop_read()
        self.progress.save()
        super().closeEvent(event)


def open_reader(pet, path=None, content=None):
    """Open the reader modelessly; if the window is already open, focus it."""
    existing = getattr(pet, 'reader', None)
    if existing is not None:
        try:
            existing.raise_(); existing.activateWindow()
            if path:
                existing.load_file(path)
            elif content is not None:
                existing._set_book(content, '（节选自粘贴文本）', '')
            return existing
        except RuntimeError:
            pet.reader = None
            if hasattr(pet, 'reader_closed'):
                pet.reader_closed()
    win = ReaderWindow(pet, path=path, content=content)
    pet.reader = win
    def _closed(_=0, w=win):
        if getattr(pet, 'reader', None) is w:
            pet.reader = None
        if hasattr(pet, 'reader_closed'):
            pet.reader_closed()
        if hasattr(pet, 'chat'):
            pet.chat.sync()
    win.finished.connect(_closed)
    win.show()
    win.raise_()
    win.activateWindow()
    return win
