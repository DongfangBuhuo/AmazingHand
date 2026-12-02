"""AmazingHand 的摄像头与 CANopen 调试台。"""

import argparse
import time
from collections import deque
from datetime import datetime
from threading import Event, Thread

import can
from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem,
    QMessageBox, QVBoxLayout, QWidget,
)
from PIL.ImageQt import ImageQt

from camera_tracking import FINGERS, MODEL_PATH, capture_camera
from canopen_link import BITRATE, CHANNEL, FINGER_PAYLOAD, GESTURE, STANDBY, HandProfile, VirtualHand


ACCENT = "#087D6D"
FINGER_COLORS = ("#138474", "#346EDA", "#7751C1", "#B96821")
FINGER_BACKGROUNDS = ("#E6F5F0", "#EDF3FD", "#F1ECFA", "#FAEFE4")
LOG_LIMIT = 100
SEND_INTERVAL = 0.1

STYLE = """
QWidget#console {
    background: #EDF2F6;
}
QLabel, QCheckBox, QPushButton, QTableWidget {
    color: #162638;
    font-size: 13px;
}
QFrame#card {
    background: #FFFFFF;
    border: 1px solid #DAE4EC;
    border-radius: 14px;
}
QLabel#appTitle {
    font-size: 29px;
    font-weight: 700;
}
QLabel#cardTitle {
    font-size: 17px;
    font-weight: 700;
}
QLabel#muted {
    color: #556B7E;
}
QLabel#mode {
    color: #0B665B;
    background: #DFF1EC;
    border-radius: 12px;
    font-weight: 600;
    padding: 5px 12px;
}
QLabel#fingerName {
    font-size: 14px;
    font-weight: 600;
}
QFrame#fingerTile {
    background: #F8FAFC;
    border: 1px solid #E7EDF3;
    border-radius: 9px;
}
QPushButton {
    padding: 7px 13px;
    background: #F4F7FA;
    border: 1px solid #D8E3EB;
    border-radius: 7px;
    font-weight: 600;
}
QPushButton:hover { background: #EAF0F6; }
QPushButton:pressed { background: #DFE9F1; }
QPushButton:disabled { color: #718598; }
QPushButton#primary {
    background: #087D6D;
    border-color: #087D6D;
    color: #FFFFFF;
}
QPushButton#primary:hover { background: #09695E; }
QPushButton#primary:disabled {
    background: #ECF2F4;
    border-color: #D8E3EB;
    color: #526879;
}
QCheckBox { spacing: 7px; }
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #8094A5;
    border-radius: 4px;
    background: #FFFFFF;
}
QCheckBox::indicator:checked {
    background: #087D6D;
    border: 4px solid #B6E4DB;
}
QTableWidget {
    background: #FFFFFF;
    alternate-background-color: #F6F9FC;
    border: 1px solid #DFE7EF;
    border-radius: 7px;
    selection-background-color: #DEF0EB;
    selection-color: #173647;
}
QHeaderView::section {
    background: #ECF2F6;
    color: #465E71;
    padding: 4px 8px;
    border: 0;
    font-weight: 600;
}
"""


def label(text, style=""):
    widget = QLabel(text)
    widget.setObjectName(style)
    return widget


def card():
    panel = QFrame()
    panel.setObjectName("card")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(10)
    return panel, layout


class VideoPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 205)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.pixmap = QPixmap()
        self.message = "摄像头未开启"

    def set_frame(self, image=None, message=""):
        self.pixmap = QPixmap() if image is None else QPixmap.fromImage(ImageQt(image))
        self.message = message
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#142332"))
        painter.drawRoundedRect(QRectF(self.rect()), 9, 9)

        if not self.pixmap.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            # 预留窄边框，画面等比缩放。
            size = self.pixmap.size().scaled(QSize(self.width() - 12, self.height() - 12),
                                             Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(0, 0, size.width(), size.height())
            target.moveCenter(QRectF(self.rect()).center())
            painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
            return

        x, y = self.width() / 2, self.height() / 2
        painter.setBrush(QColor("#22384A"))
        painter.drawRoundedRect(QRectF(x - 28, y - 45, 56, 52), 12, 12)
        painter.setPen(QPen(QColor("#8DC7BB"), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(x - 15, y - 30, 30, 22), 5, 5)
        painter.drawEllipse(QRectF(x - 5.5, y - 24.5, 11, 11))
        painter.setPen(QColor("#D3E1EC"))
        painter.drawText(QRectF(8, y + 15, self.width() - 16, 24),
                         Qt.AlignmentFlag.AlignCenter, self.message)


class HandConsole(QWidget):
    def __init__(self, link, camera_index=0):
        super().__init__()
        self.link = link
        self.profile = link.profile
        self.camera_index = camera_index
        self.stop = Event()
        self.latest_frame = deque(maxlen=1)
        self.errors = deque(maxlen=1)
        self.worker = None
        self.last_frame_at = None
        self.last_sent = 0.0
        self.packet_count = 0
        self.bars = []
        self.readouts = []

        self.setObjectName("console")
        self.setWindowTitle("AmazingHand · 灵巧手上位机")
        self.setMinimumSize(940, 670)
        self.resize(1170, 770)
        self.setStyleSheet(STYLE)
        self.build_layout()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(28)

    def build_layout(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.addWidget(label("AmazingHand  灵巧手上位机", "appTitle"))
        header.addStretch()
        header.addWidget(label(
            f"CANopen 模拟  ·  节点 {self.profile.node_id}  ·  固件 {BITRATE // 1000} kbit/s", "mode"))
        layout.addLayout(header)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        top_row.addWidget(self.camera_card(), stretch=7)
        top_row.addWidget(self.finger_card(), stretch=3)
        layout.addLayout(top_row, stretch=1)
        layout.addWidget(self.log_card())

    def camera_card(self):
        panel, layout = card()
        toolbar = QHBoxLayout()
        toolbar.addWidget(label("摄像头预览", "cardTitle"))
        toolbar.addStretch()
        self.camera_status = label("未开启", "muted")
        toolbar.addWidget(self.camera_status)
        self.camera_button = QPushButton("开启摄像头")
        self.camera_button.setObjectName("primary")
        self.camera_button.clicked.connect(self.toggle_camera)
        toolbar.addWidget(self.camera_button)
        layout.addLayout(toolbar)
        self.preview = VideoPreview()
        layout.addWidget(self.preview, stretch=1)
        return panel

    def finger_card(self):
        panel, layout = card()
        panel.setMinimumWidth(264)
        layout.addWidget(label("四指弯曲量", "cardTitle"))

        for i, name in enumerate(self.profile.finger_names):
            tile = QFrame()
            tile.setObjectName("fingerTile")
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(12, 5, 12, 8)
            tile_layout.setSpacing(5)
            tile_layout.addStretch()
            row = QHBoxLayout()
            row.addWidget(label(name, "fingerName"))
            row.addStretch()
            readout = label("—")
            readout.setStyleSheet(f"font-size: 23px; font-weight: 700; color: {FINGER_COLORS[i]};")
            row.addWidget(readout)
            tile_layout.addLayout(row)

            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setValue(0)
            bar.setFixedHeight(7)
            bar.setStyleSheet(
                f"QProgressBar {{ background: {FINGER_BACKGROUNDS[i]}; border: 0; border-radius: 3px; }}"
                f"QProgressBar::chunk {{ background: {FINGER_COLORS[i]}; border-radius: 3px; }}"
            )
            tile_layout.addWidget(bar)
            tile_layout.addStretch()
            layout.addWidget(tile, stretch=1)
            self.bars.append(bar)
            self.readouts.append(readout)

        self.tracking_status = label("等待摄像头画面", "muted")
        layout.addWidget(self.tracking_status)
        return panel

    def log_card(self):
        panel, layout = card()
        toolbar = QHBoxLayout()
        toolbar.addWidget(label("CAN 收发记录", "cardTitle"))
        self.count_label = label("已收 0 帧", "muted")
        toolbar.addWidget(self.count_label)
        toolbar.addStretch()
        self.auto_send = QCheckBox("跟随手势发送")
        self.auto_send.setChecked(True)
        self.auto_send.toggled.connect(self.show_can_status)
        toolbar.addWidget(self.auto_send)
        self.mode_button = QPushButton("进入手势模式")
        self.mode_button.clicked.connect(self.toggle_mode)
        toolbar.addWidget(self.mode_button)
        self.test_button = QPushButton("发送测试帧")
        self.test_button.clicked.connect(self.send_test)
        self.test_button.setEnabled(False)
        toolbar.addWidget(self.test_button)
        clear = QPushButton("清空记录")
        clear.clicked.connect(self.clear_log)
        toolbar.addWidget(clear)
        layout.addLayout(toolbar)

        self.log = QTableWidget(0, 5)
        self.log.setHorizontalHeaderLabels(("时间", "方向", "CAN ID", "数据（十六进制）", "四指数据 / 命令"))
        self.log.verticalHeader().hide()
        self.log.verticalHeader().setDefaultSectionSize(25)
        self.log.setShowGrid(False)
        self.log.setAlternatingRowColors(True)
        self.log.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.log.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.log.setFixedHeight(138)
        headers = self.log.horizontalHeader()
        headers.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        headers.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column, width in enumerate((124, 74, 86)):
            headers.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.log.setColumnWidth(column, width)
        layout.addWidget(self.log)

        self.can_status = label("待机 · 点击「进入手势模式」开始测试", "muted")
        layout.addWidget(self.can_status)
        return panel

    def show_can_status(self):
        if self.link.mode == STANDBY:
            status = "待机 · 点击「进入手势模式」开始测试"
        elif self.auto_send.isChecked():
            status = "手势模式 · 等待完整四指数据"
        else:
            status = "手势模式 · 自动发送已暂停"
        self.can_status.setText(status)

    def clear_log(self):
        self.log.setRowCount(0)
        self.packet_count = 0
        self.count_label.setText("已收 0 帧")
        self.show_can_status()

    def append_packet(self, direction, frame):
        scrollbar = self.log.verticalScrollBar()
        follow_latest = scrollbar.value() == scrollbar.maximum()
        if self.log.rowCount() >= LOG_LIMIT:
            self.log.removeRow(0)
        row = self.log.rowCount()
        self.log.insertRow(row)
        moment = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        payload = frame.data.hex(" ").upper()
        fields = (moment, direction, f"0x{frame.arbitration_id:03X}", payload,
                  self.profile.describe(frame))
        for column, field in enumerate(fields):
            item = QTableWidgetItem(field)
            if column != 1:
                item.setFont(QFont("Consolas", 10))
            else:
                item.setForeground(QColor(ACCENT if direction == "接收" else "#346EDA"))
            self.log.setItem(row, column, item)
        if follow_latest:
            self.log.scrollToBottom()

    def exchange(self, identifier, data):
        try:
            sent, reply = self.link.exchange(identifier, data)
        except can.CanError as error:
            self.can_status.setText(f"模拟发送失败：{error}")
            return False
        self.append_packet("发送", sent)
        if reply is not None:
            self.append_packet("接收", reply)
            self.packet_count += 1
            self.count_label.setText(f"已收 {self.packet_count} 帧")
        if identifier == self.profile.target_id:
            self.can_status.setText("模拟下位机已回传指令值" if reply is not None else "模拟下位机未回传")
        return True

    def toggle_mode(self):
        mode = GESTURE if self.link.mode == STANDBY else STANDBY
        if mode == GESTURE and not self.link.operational:
            if not self.exchange(0, bytes((1, self.profile.node_id))):
                return
        if self.exchange(self.profile.mode_id, bytes((mode,))):
            self.mode_button.setText("切回待机" if mode == GESTURE else "进入手势模式")
            self.test_button.setEnabled(mode == GESTURE)
            self.last_sent = 0.0
            self.show_can_status()

    def send_test(self):
        if self.link.mode == GESTURE:
            self.exchange(self.profile.target_id, FINGER_PAYLOAD.pack(0, 750, 0, 0))

    def toggle_camera(self):
        if self.worker is not None:
            self.stop.set()
            self.camera_button.setEnabled(False)
            self.clear_preview("正在关闭", "摄像头正在关闭")
            self.show_can_status()
            return

        self.stop.clear()
        self.latest_frame.clear()
        self.errors.clear()
        self.last_sent = 0.0
        self.last_frame_at = None
        self.clear_preview("正在开启", "正在加载摄像头和识别模型")
        self.camera_button.setText("关闭摄像头")
        self.worker = Thread(target=capture_camera, daemon=True,
                             args=(self.stop, self.latest_frame, self.errors, self.camera_index))
        self.worker.start()

    def show_readings(self, readings):
        for index, bar in enumerate(self.bars):
            value = readings[index] if readings else None
            self.readouts[index].setText("—" if value is None else f"{value}%")
            bar.setValue(0 if value is None else value)

    def clear_preview(self, camera_status, message):
        self.preview.set_frame(message=message)
        self.camera_status.setText(camera_status)
        self.tracking_status.setText("等待摄像头画面")
        self.show_readings(())

    def display_frame(self, preview, readings, captured_at):
        self.preview.set_frame(preview)
        self.camera_status.setText(f"摄像头 {self.camera_index} · {preview.width} × {preview.height}")
        self.show_readings(readings)
        valid = len(readings) == len(FINGERS) and None not in readings
        self.tracking_status.setText("正在追踪四指" if valid else "等待识别完整四指")
        if self.auto_send.isChecked() and self.link.mode == GESTURE:
            if not valid:
                self.can_status.setText("四指数据不完整，等待新数据")
            elif captured_at - self.last_sent >= SEND_INTERVAL:
                self.last_sent = captured_at
                self.exchange(self.profile.target_id, FINGER_PAYLOAD.pack(*(value * 10 for value in readings)))

    def refresh(self):
        if self.worker is None:
            return
        if not self.worker.is_alive():
            self.worker = None
            self.latest_frame.clear()
            failed = bool(self.errors)
            message = self.errors.pop() if failed else "摄像头未开启"
            self.clear_preview("摄像头错误" if failed else "未开启", message)
            self.camera_button.setText("开启摄像头")
            self.camera_button.setEnabled(True)
            self.show_can_status()
            return
        if self.stop.is_set():
            return

        try:
            frame = self.latest_frame.popleft()
        except IndexError:
            frame = None
        now = time.monotonic()
        if frame is not None and now - frame[2] <= 0.5:
            self.last_frame_at = frame[2]
            self.display_frame(*frame)
        elif self.last_frame_at is not None and now - self.last_frame_at > 0.5:
            self.clear_preview("等待画面", "摄像头画面暂未更新")
            self.show_can_status()
            self.last_frame_at = None

    def closeEvent(self, event):
        self.stop.set()
        self.timer.stop()
        if self.worker is not None:
            self.worker.join(timeout=0.35)
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description="AmazingHand CANopen 模拟上位机")
    parser.add_argument("--camera", type=int, default=0, help="OpenCV 摄像头编号，默认 0")
    parser.add_argument("--node-id", type=int, default=1, help="模拟节点号，默认 1")
    args = parser.parse_args()
    application = QApplication([])
    application.setFont(QFont("Microsoft YaHei UI", 10))
    try:
        profile = HandProfile(args.node_id)
        if profile.finger_names != tuple(name for name, _, _ in FINGERS):
            raise ValueError("对象字典与识别程序的四指顺序不一致")
        if not MODEL_PATH.is_file():
            raise FileNotFoundError("缺少手部模型，请先运行 setup.ps1")
    except (OSError, SyntaxError, ValueError, KeyError, AttributeError) as error:
        QMessageBox.critical(None, "无法启动上位机", str(error))
        return 1

    with (
        can.Bus(interface="virtual", channel=CHANNEL, ignore_config=True) as sender,
        can.Bus(interface="virtual", channel=CHANNEL, ignore_config=True) as receiver,
    ):
        window = HandConsole(VirtualHand(profile, sender, receiver), args.camera)
        window.show()
        return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
