from __future__ import annotations

import logging
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Qt, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from models.audio_result import AudioResult
from models.history_entry import HistoryEntry
from services.tts_service import TtsService
from storage.history_manager import HistoryManager
from storage.settings_manager import SettingsManager
from ui.loading_dialog import LoadingDialog
from workers.tts_worker import TtsWorker


class MainWindow(QMainWindow):
    MAX_CHARACTERS = 4096

    def __init__(self) -> None:
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.settings = SettingsManager()
        self.history = HistoryManager()
        self.tts_service = TtsService()
        self.current_result: AudioResult | None = None
        self.current_history_id = ""
        self.worker_thread: QThread | None = None
        self.worker: TtsWorker | None = None
        self.loading_dialog: LoadingDialog | None = None
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.8)
        self.media_player = QMediaPlayer(self)
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.playbackStateChanged.connect(self._playback_state_changed)
        self.media_player.mediaStatusChanged.connect(self._media_status_changed)
        self.media_player.errorOccurred.connect(self._playback_error)

        self.setWindowTitle("Text to Speech")
        self.resize(1180, 780)
        self.setMinimumSize(900, 640)
        self._build_ui()
        self._apply_styles()
        self._load_settings()
        self._refresh_history()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("appRoot")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(28, 22, 28, 18)
        root_layout.setSpacing(18)

        header = QHBoxLayout()
        header.setSpacing(12)
        brand = QVBoxLayout()
        brand.setSpacing(2)
        title = QLabel("Text to Speech")
        title.setObjectName("title")
        subtitle = QLabel("Tạo giọng đọc tự nhiên từ nội dung của bạn")
        subtitle.setObjectName("subtitle")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        header.addLayout(brand)
        header.addStretch()
        self.api_status = QLabel("API chưa cấu hình")
        self.api_status.setObjectName("apiStatus")
        header.addWidget(self.api_status, 0, Qt.AlignmentFlag.AlignVCenter)
        root_layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.tabs.setIconSize(self.tabs.iconSize())
        self.tabs.addTab(
            self._build_generator_tab(),
            self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
            "Tạo giọng nói",
        )
        self.tabs.addTab(
            self._build_history_tab(),
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView),
            "Lịch sử",
        )
        root_layout.addWidget(self.tabs, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Sẵn sàng")

    def _build_generator_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("workspaceSplitter")
        splitter.setChildrenCollapsible(False)

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setObjectName("sidebarScroll")
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 14, 0)
        sidebar_layout.setSpacing(12)

        credentials = self._create_panel(
            "Kết nối API", "Khóa được lưu cục bộ trong file .env"
        )
        credentials_layout = credentials.layout()
        assert isinstance(credentials_layout, QVBoxLayout)

        api_label = QLabel("API Key")
        api_label.setObjectName("fieldLabel")
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Nhập API Key")
        self.api_key_input.setClearButtonEnabled(True)
        self.api_key_input.setMinimumHeight(40)

        self.reveal_key_button = QToolButton()
        self.reveal_key_button.setCheckable(True)
        self.reveal_key_button.setToolTip("Hiện hoặc ẩn API Key")
        self.reveal_key_button.setFixedSize(40, 40)
        self.reveal_key_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        )
        self.reveal_key_button.toggled.connect(self._toggle_api_key)

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        key_row.addWidget(self.api_key_input, 1)
        key_row.addWidget(self.reveal_key_button)

        self.save_key_button = QPushButton("Lưu khóa")
        self.save_key_button.setObjectName("secondaryButton")
        self.save_key_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self.save_key_button.clicked.connect(self._save_api_key)
        credentials_layout.addWidget(api_label)
        credentials_layout.addLayout(key_row)
        credentials_layout.addWidget(self.save_key_button)
        sidebar_layout.addWidget(credentials)

        controls = self._create_panel(
            "Thiết lập giọng đọc", "Chọn model, chất giọng và tốc độ"
        )
        controls_layout = controls.layout()
        assert isinstance(controls_layout, QVBoxLayout)

        self.model_combo = QComboBox()
        self.model_combo.addItems(["tts-1"])
        self.model_combo.setMinimumHeight(40)
        self.voice_combo = QComboBox()
        self.voice_combo.addItems(["alloy", "echo", "fable", "onyx", "nova", "shimmer"])
        self.voice_combo.setMinimumHeight(40)

        speed_row = QWidget()
        speed_layout = QHBoxLayout(speed_row)
        speed_layout.setContentsMargins(0, 0, 0, 0)
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(25, 400)
        self.speed_slider.setSingleStep(5)
        self.speed_slider.setPageStep(25)
        self.speed_slider.setValue(100)
        self.speed_value = QLabel("1.00x")
        self.speed_value.setObjectName("valueLabel")
        self.speed_value.setMinimumWidth(58)
        self.speed_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.speed_slider.valueChanged.connect(
            lambda value: self.speed_value.setText(f"{value / 100:.2f}x")
        )
        speed_layout.addWidget(self.speed_slider, 1)
        speed_layout.addWidget(self.speed_value)

        for label_text, widget in (
            ("Model", self.model_combo),
            ("Giọng đọc", self.voice_combo),
            ("Tốc độ", speed_row),
        ):
            label = QLabel(label_text)
            label.setObjectName("fieldLabel")
            controls_layout.addWidget(label)
            controls_layout.addWidget(widget)
        sidebar_layout.addWidget(controls)
        sidebar_layout.addStretch()
        sidebar_scroll.setWidget(sidebar)
        sidebar_scroll.setMinimumWidth(300)
        sidebar_scroll.setMaximumWidth(380)

        editor_panel = QFrame()
        editor_panel.setObjectName("editorPanel")
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(20, 18, 20, 18)
        editor_layout.setSpacing(12)

        editor_header = QHBoxLayout()
        editor_header.setSpacing(8)
        editor_heading = QVBoxLayout()
        editor_heading.setSpacing(2)
        editor_label = QLabel("Nội dung")
        editor_label.setObjectName("panelTitle")
        editor_hint = QLabel("Nhập tối đa 4.096 ký tự cho mỗi lần tạo")
        editor_hint.setObjectName("panelDescription")
        editor_heading.addWidget(editor_label)
        editor_heading.addWidget(editor_hint)
        self.character_count = QLabel(f"0 / {self.MAX_CHARACTERS}")
        self.character_count.setObjectName("characterCount")
        editor_header.addLayout(editor_heading)
        editor_header.addStretch()
        editor_header.addWidget(self.character_count, 0, Qt.AlignmentFlag.AlignTop)
        editor_layout.addLayout(editor_header)

        self.text_input = QTextEdit()
        self.text_input.setObjectName("textEditor")
        self.text_input.setAcceptRichText(False)
        self.text_input.setPlaceholderText(
            "Nhập hoặc dán nội dung bạn muốn chuyển thành giọng nói..."
        )
        self.text_input.textChanged.connect(self._update_character_count)
        editor_layout.addWidget(self.text_input, 1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.result_hint = QLabel("File âm thanh sẽ sẵn sàng sau khi tạo")
        self.result_hint.setObjectName("footerHint")
        actions.addStretch()
        self.preview_button = QPushButton("Phát thử")
        self.preview_button.setEnabled(False)
        self.preview_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        )
        self.preview_button.clicked.connect(self._toggle_preview)
        self.save_audio_button = QPushButton("Lưu file")
        self.save_audio_button.setEnabled(False)
        self.save_audio_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self.save_audio_button.clicked.connect(self._save_audio)
        self.generate_button = QPushButton("Tạo giọng nói")
        self.generate_button.setObjectName("primaryButton")
        self.generate_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        )
        self.generate_button.clicked.connect(self._generate)
        actions.addWidget(self.preview_button)
        actions.addWidget(self.save_audio_button)
        actions.addWidget(self.generate_button)
        editor_layout.addWidget(self.result_hint)
        editor_layout.addLayout(actions)

        splitter.addWidget(sidebar_scroll)
        splitter.addWidget(editor_panel)
        splitter.setSizes([330, 760])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        return page

    def _build_history_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(14)

        toolbar = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        history_label = QLabel("Lịch sử chuyển đổi")
        history_label.setObjectName("panelTitle")
        history_hint = QLabel("Mở lại file đã tạo hoặc thư mục lưu trữ")
        history_hint.setObjectName("panelDescription")
        heading.addWidget(history_label)
        heading.addWidget(history_hint)
        toolbar.addLayout(heading)
        toolbar.addStretch()

        self.open_file_button = QPushButton("Mở file")
        self.open_file_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        )
        self.open_file_button.clicked.connect(self._open_selected_file)
        self.open_folder_button = QPushButton("Mở thư mục")
        self.open_folder_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon)
        )
        self.open_folder_button.clicked.connect(self._open_selected_folder)
        self.clear_history_button = QPushButton("Xóa lịch sử")
        self.clear_history_button.setObjectName("dangerButton")
        self.clear_history_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        )
        self.clear_history_button.clicked.connect(self._clear_history)
        toolbar.addWidget(self.open_file_button)
        toolbar.addWidget(self.open_folder_button)
        toolbar.addWidget(self.clear_history_button)
        layout.addLayout(toolbar)

        self.history_table = QTableWidget(0, 6)
        self.history_table.setHorizontalHeaderLabels(
            ["Thời gian", "Model", "Tốc độ", "Ký tự", "Trạng thái", "Đường dẫn"]
        )
        self.history_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.history_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.setAlternatingRowColors(True)
        self.history_table.setShowGrid(False)
        self.history_table.setWordWrap(False)
        self.history_table.setFrameShape(QFrame.Shape.NoFrame)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.verticalHeader().setDefaultSectionSize(46)
        self.history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.history_table.horizontalHeader().setSectionResizeMode(
            5, QHeaderView.ResizeMode.Stretch
        )
        self.history_table.doubleClicked.connect(self._open_selected_file)
        self.empty_history_label = QLabel(
            "Chưa có lịch sử chuyển đổi.\nCác file đã tạo sẽ xuất hiện tại đây."
        )
        self.empty_history_label.setObjectName("emptyState")
        self.empty_history_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.history_table, 1)
        layout.addWidget(self.empty_history_label, 1)
        return page

    @staticmethod
    def _create_panel(title: str, description: str) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(16, 15, 16, 16)
        panel_layout.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("panelTitle")
        hint = QLabel(description)
        hint.setObjectName("panelDescription")
        hint.setWordWrap(True)
        panel_layout.addWidget(heading)
        panel_layout.addWidget(hint)
        panel_layout.addSpacing(4)
        return panel

    def _apply_styles(self) -> None:
        QApplication.instance().setFont(QFont("Segoe UI", 10))
        self.setStyleSheet(
            """
            QMainWindow, QWidget#appRoot {
                background: #f5f7fa;
                color: #17212b;
            }
            QWidget {
                color: #17212b;
            }
            QLabel#title {
                font-size: 26px;
                font-weight: 700;
            }
            QLabel#subtitle {
                color: #667085;
                font-size: 10pt;
            }
            QLabel#apiStatus {
                color: #176b45;
                background: #e8f5ee;
                border: 1px solid #b9dfca;
                border-radius: 5px;
                padding: 7px 11px;
                font-weight: 600;
            }
            QLabel#apiStatus[configured="false"] {
                color: #8a4b08;
                background: #fff5e6;
                border-color: #efd4a8;
            }
            QLabel#panelTitle {
                font-size: 11pt;
                font-weight: 700;
            }
            QLabel#panelDescription, QLabel#footerHint {
                color: #758195;
                font-size: 9pt;
            }
            QLabel#emptyState {
                color: #758195;
                background: #ffffff;
                border: 1px dashed #cbd4de;
                border-radius: 8px;
                font-size: 10pt;
                padding: 24px;
            }
            QLabel#fieldLabel {
                color: #344054;
                font-size: 9pt;
                font-weight: 600;
            }
            QFrame#panel {
                background: #ffffff;
                border: 1px solid #dde3ea;
                border-radius: 8px;
            }
            QFrame#editorPanel {
                background: #ffffff;
                border: 1px solid #d8e0e8;
                border-radius: 8px;
            }
            QScrollArea#sidebarScroll {
                background: transparent;
                border: 0;
            }
            QWidget#sidebar {
                background: transparent;
            }
            QLineEdit, QComboBox {
                background: #ffffff;
                border: 1px solid #c8d1dc;
                border-radius: 6px;
                padding: 7px 10px;
                selection-background-color: #1769aa;
            }
            QTextEdit#textEditor {
                background: #fbfcfd;
                border: 1px solid #c8d1dc;
                border-radius: 7px;
                padding: 14px;
                font-size: 11.5pt;
                line-height: 1.5;
                selection-background-color: #1769aa;
            }
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus {
                border: 2px solid #2b7bbb;
            }
            QComboBox::drop-down {
                border: 0;
                width: 28px;
            }
            QComboBox QAbstractItemView {
                background: white;
                border: 1px solid #c8d1dc;
                selection-background-color: #e8f1f8;
                selection-color: #17212b;
                padding: 4px;
            }
            QPushButton, QToolButton {
                background: #ffffff;
                border: 1px solid #bfc9d4;
                border-radius: 6px;
                padding: 8px 13px;
                min-height: 22px;
                font-weight: 600;
            }
            QToolButton {
                padding: 0;
            }
            QPushButton:hover, QToolButton:hover {
                background: #eef3f7;
                border-color: #9eacba;
            }
            QPushButton:pressed, QToolButton:pressed {
                background: #e3eaf0;
            }
            QPushButton:disabled {
                color: #98a2ad;
                background: #f0f2f5;
                border-color: #d8dee5;
            }
            QPushButton#primaryButton {
                background: #156da8;
                color: white;
                border-color: #156da8;
                font-weight: 600;
                padding-left: 18px;
                padding-right: 18px;
            }
            QPushButton#primaryButton:hover {
                background: #0f5f96;
                border-color: #0f5f96;
            }
            QPushButton#dangerButton {
                color: #b42318;
                border-color: #e6b8b3;
                background: #fffafa;
            }
            QPushButton#dangerButton:hover {
                background: #fff0ef;
            }
            QLabel#valueLabel {
                background: #e7f2f9;
                color: #0f5f96;
                border: 1px solid #c5dfef;
                border-radius: 5px;
                padding: 6px;
                font-weight: 600;
            }
            QLabel#characterCount {
                color: #58677a;
                background: #f1f4f7;
                border-radius: 5px;
                padding: 5px 9px;
                font-size: 9pt;
                font-weight: 600;
            }
            QLabel#characterCount[overLimit="true"] {
                color: #b42318;
                background: #fff0ef;
            }
            QTabWidget::pane {
                border: 0;
                background: transparent;
            }
            QTabBar::tab {
                background: transparent;
                color: #667085;
                padding: 10px 16px;
                margin-right: 4px;
                border-bottom: 3px solid transparent;
            }
            QTabBar::tab:selected {
                color: #105f94;
                border-bottom-color: #156da8;
                font-weight: 600;
            }
            QTabBar::tab:hover:!selected {
                color: #344054;
                background: #edf1f5;
            }
            QSplitter::handle {
                background: transparent;
                width: 8px;
            }
            QTableWidget {
                background: #ffffff;
                alternate-background-color: #f8fafc;
                border: 1px solid #d8e0e8;
                border-radius: 7px;
                selection-background-color: #e5f0f7;
                selection-color: #17212b;
                outline: 0;
            }
            QTableWidget::item {
                padding: 8px;
                border-bottom: 1px solid #edf0f3;
            }
            QHeaderView::section {
                background: #eef2f6;
                color: #475467;
                border: 0;
                border-bottom: 1px solid #d8e0e8;
                padding: 10px 8px;
                font-weight: 600;
            }
            QSlider::groove:horizontal {
                height: 5px;
                background: #dce3e9;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #2780b9;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                width: 16px;
                height: 16px;
                margin: -6px 0;
                background: #ffffff;
                border: 2px solid #1770aa;
                border-radius: 8px;
            }
            QStatusBar {
                background: #ffffff;
                color: #667085;
                border-top: 1px solid #e3e7ec;
                padding-left: 12px;
            }
            QProgressBar {
                border: 1px solid #cbd4dd;
                border-radius: 4px;
                background: #ffffff;
                min-height: 14px;
            }
            QProgressBar::chunk {
                background: #1769aa;
            }
            """
        )

    def _load_settings(self) -> None:
        api_key = self.settings.get_api_key()
        self.api_key_input.setText(api_key)
        self._set_api_status(bool(api_key))
        self.model_combo.setCurrentText(str(self.settings.get("model", "tts-1")))
        self.voice_combo.setCurrentText(str(self.settings.get("voice", "alloy")))
        speed = float(self.settings.get("speed", 1.0))
        self.speed_slider.setValue(max(25, min(400, round(speed * 100))))

    def _save_api_key(self) -> None:
        api_key = self.api_key_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "Thiếu API Key", "Vui lòng nhập API Key trước khi lưu.")
            return
        try:
            self.settings.save_api_key(api_key)
        except OSError as exc:
            QMessageBox.critical(self, "Không thể lưu", str(exc))
            return
        self.statusBar().showMessage("Đã lưu API Key vào .env", 4000)
        self._set_api_status(True)

    def _set_api_status(self, configured: bool) -> None:
        self.api_status.setText("API đã cấu hình" if configured else "API chưa cấu hình")
        self.api_status.setProperty("configured", configured)
        self.api_status.style().unpolish(self.api_status)
        self.api_status.style().polish(self.api_status)

    def _toggle_api_key(self, checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.api_key_input.setEchoMode(mode)

    def _update_character_count(self) -> None:
        count = len(self.text_input.toPlainText())
        self.character_count.setText(f"{count} / {self.MAX_CHARACTERS}")
        self.character_count.setProperty("overLimit", count > self.MAX_CHARACTERS)
        self.character_count.style().unpolish(self.character_count)
        self.character_count.style().polish(self.character_count)

    def _generate(self) -> None:
        text = self.text_input.toPlainText().strip()
        api_key = self.api_key_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "Thiếu API Key", "Vui lòng nhập API Key.")
            self.api_key_input.setFocus()
            return
        if not text:
            QMessageBox.warning(self, "Thiếu nội dung", "Vui lòng nhập nội dung.")
            self.text_input.setFocus()
            return
        if len(text) > self.MAX_CHARACTERS:
            QMessageBox.warning(
                self,
                "Nội dung quá dài",
                f"API hỗ trợ tối đa {self.MAX_CHARACTERS} ký tự.",
            )
            return

        model = self.model_combo.currentText()
        voice = self.voice_combo.currentText()
        speed = self.speed_slider.value() / 100
        self.settings.save_value("model", model)
        self.settings.save_value("voice", voice)
        self.settings.save_value("speed", speed)

        entry = HistoryEntry.create(
            model=model,
            speed=speed,
            character_count=len(text),
            status="Đang xử lý",
        )
        self.history.add(entry)
        self.current_history_id = entry.id
        self._refresh_history()

        arguments = {
            "api_url": self.settings.get_api_url(),
            "api_key": api_key,
            "text": text,
            "model": model,
            "voice": voice,
            "speed": speed,
            "response_format": "mp3",
        }
        self.worker_thread = QThread(self)
        self.worker = TtsWorker(self.tts_service, arguments)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.status_changed.connect(self._set_processing_status)
        self.worker.progress_changed.connect(self._set_processing_progress)
        self.worker.succeeded.connect(self._generation_succeeded)
        self.worker.failed.connect(self._generation_failed)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self._thread_finished)

        self.media_player.stop()
        self.media_player.setSource(QUrl())
        self.generate_button.setEnabled(False)
        self.preview_button.setEnabled(False)
        self.save_audio_button.setEnabled(False)
        self.current_result = None
        self.loading_dialog = LoadingDialog(self)
        self.loading_dialog.show()
        self.worker_thread.start()

    def _set_processing_status(self, text: str) -> None:
        self.statusBar().showMessage(text)
        if self.loading_dialog:
            self.loading_dialog.set_status(text)

    def _set_processing_progress(self, received: int, total: int) -> None:
        if self.loading_dialog:
            self.loading_dialog.set_progress(received, total)

    def _generation_succeeded(self, result: object) -> None:
        if not isinstance(result, AudioResult):
            self._generation_failed("Worker trả về dữ liệu không hợp lệ.")
            return
        self.current_result = result
        self.media_player.setSource(QUrl.fromLocalFile(str(result.temp_path)))
        self.history.update(
            self.current_history_id,
            status="Đã tạo",
            file_path=str(result.temp_path),
        )
        self.preview_button.setEnabled(True)
        self.save_audio_button.setEnabled(True)
        self.result_hint.setText("File đã sẵn sàng. Bạn có thể phát thử trước khi lưu")
        self.statusBar().showMessage("Đã tạo file âm thanh. Chọn Lưu file để lưu lâu dài.")
        self._refresh_history()

    def _generation_failed(self, message: str) -> None:
        self.history.update(self.current_history_id, status="Thất bại")
        self.statusBar().showMessage("Tạo giọng nói thất bại")
        self.result_hint.setText("Không thể tạo file âm thanh")
        self._refresh_history()
        QMessageBox.critical(self, "Không thể tạo giọng nói", message)

    def _toggle_preview(self) -> None:
        if not self.current_result or not self.current_result.temp_path.exists():
            QMessageBox.warning(self, "Không có file", "File âm thanh tạm không còn tồn tại.")
            self.preview_button.setEnabled(False)
            return

        state = self.media_player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
            return

        if self.media_player.source().isEmpty():
            self.media_player.setSource(
                QUrl.fromLocalFile(str(self.current_result.temp_path))
            )
        self.media_player.play()

    def _playback_state_changed(
        self, state: QMediaPlayer.PlaybackState
    ) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.preview_button.setText("Tạm dừng" if playing else "Phát thử")
        self.preview_button.setIcon(
            self.style().standardIcon(
                QStyle.StandardPixmap.SP_MediaPause
                if playing
                else QStyle.StandardPixmap.SP_MediaPlay
            )
        )
        if playing:
            self.result_hint.setText("Đang phát bản xem trước...")
        elif self.current_result:
            self.result_hint.setText("File đã sẵn sàng. Bạn có thể phát thử trước khi lưu")

    def _media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.media_player.setPosition(0)
            self.result_hint.setText("Đã phát xong bản xem trước")

    def _playback_error(
        self, _error: QMediaPlayer.Error, error_string: str
    ) -> None:
        if not error_string:
            return
        self.logger.error("Audio preview failed: %s", error_string)
        self.result_hint.setText("Không thể phát bản xem trước")
        QMessageBox.warning(
            self,
            "Không thể phát âm thanh",
            f"Trình phát không thể mở file này:\n{error_string}",
        )

    def _thread_finished(self) -> None:
        if self.loading_dialog:
            self.loading_dialog.close()
            self.loading_dialog.deleteLater()
            self.loading_dialog = None
        if self.worker_thread:
            self.worker_thread.deleteLater()
        self.worker_thread = None
        self.worker = None
        self.generate_button.setEnabled(True)

    def _save_audio(self) -> None:
        if not self.current_result or not self.current_result.temp_path.exists():
            QMessageBox.warning(self, "Không có file", "File tạm không còn tồn tại.")
            self.save_audio_button.setEnabled(False)
            return

        last_directory = str(
            self.settings.get("last_save_directory", str(Path.home() / "Downloads"))
        )
        default_name = datetime.now().strftime("tts_%Y%m%d_%H%M%S")
        extension = self.current_result.extension or "mp3"
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Lưu file âm thanh",
            str(Path(last_directory) / f"{default_name}.{extension}"),
            f"Audio (*.{extension});;Tất cả file (*)",
        )
        if not target:
            return

        target_path = Path(target)
        if not target_path.suffix:
            target_path = target_path.with_suffix(f".{extension}")
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            temp_target = target_path.with_name(f".{target_path.name}.tmp")
            shutil.copyfile(self.current_result.temp_path, temp_target)
            temp_target.replace(target_path)
        except OSError as exc:
            self.logger.exception("Failed to save audio to %s", target_path)
            QMessageBox.critical(self, "Không thể lưu file", str(exc))
            return

        self.settings.save_value("last_save_directory", str(target_path.parent))
        self.history.update(
            self.current_history_id,
            status="Đã lưu",
            file_path=str(target_path),
        )
        self._refresh_history()
        self.statusBar().showMessage(f"Đã lưu: {target_path}", 7000)

    def _refresh_history(self) -> None:
        entries = self.history.list_entries()
        self.history_table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            try:
                created = datetime.fromisoformat(entry.created_at).strftime("%d/%m/%Y %H:%M:%S")
            except ValueError:
                created = entry.created_at
            values = (
                created,
                entry.model,
                f"{entry.speed:.2f}x",
                str(entry.character_count),
                entry.status,
                entry.file_path,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, entry.id)
                if column == 5:
                    item.setToolTip(value)
                if column in (2, 3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 4:
                    status_colors = {
                        "Đã lưu": ("#176b45", "#e8f5ee"),
                        "Đã tạo": ("#105f94", "#e7f2f9"),
                        "Đang xử lý": ("#8a4b08", "#fff5e6"),
                        "Thất bại": ("#b42318", "#fff0ef"),
                    }
                    foreground, background = status_colors.get(
                        entry.status, ("#475467", "#f1f4f7")
                    )
                    item.setForeground(QBrush(QColor(foreground)))
                    item.setBackground(QBrush(QColor(background)))
                self.history_table.setItem(row, column, item)

        has_entries = bool(entries)
        self.history_table.setVisible(has_entries)
        self.empty_history_label.setVisible(not has_entries)
        self.open_file_button.setEnabled(has_entries)
        self.open_folder_button.setEnabled(has_entries)
        self.clear_history_button.setEnabled(has_entries)

    def _selected_path(self) -> Path | None:
        row = self.history_table.currentRow()
        if row < 0 and self.history_table.rowCount() > 0:
            row = 0
        item = self.history_table.item(row, 5) if row >= 0 else None
        if not item or not item.text():
            QMessageBox.information(self, "Chưa có file", "Bản ghi này chưa có đường dẫn file.")
            return None
        path = Path(item.text())
        if not path.exists():
            QMessageBox.warning(self, "Không tìm thấy file", f"File không còn tồn tại:\n{path}")
            return None
        return path

    def _open_selected_file(self, *_args: object) -> None:
        path = self._selected_path()
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _open_selected_folder(self) -> None:
        path = self._selected_path()
        if not path:
            return
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(path)])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        except OSError as exc:
            QMessageBox.critical(self, "Không thể mở thư mục", str(exc))

    def _clear_history(self) -> None:
        answer = QMessageBox.question(
            self,
            "Xóa lịch sử",
            "Xóa toàn bộ lịch sử? Các file âm thanh đã lưu sẽ được giữ nguyên.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.history.clear()
        self._refresh_history()
        self.statusBar().showMessage("Đã xóa lịch sử", 4000)

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self.worker_thread and self.worker_thread.isRunning():
            QMessageBox.information(
                self,
                "Đang xử lý",
                "Vui lòng chờ yêu cầu hiện tại hoàn tất trước khi đóng ứng dụng.",
            )
            event.ignore()
            return
        self.media_player.stop()
        event.accept()
