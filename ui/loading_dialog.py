from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QVBoxLayout, QWidget


class LoadingDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Đang xử lý")
        self.setModal(True)
        self.setFixedWidth(420)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)

        title_label = QLabel("Đang tạo giọng nói")
        title_label.setObjectName("loadingTitle")
        self.status_label = QLabel("Đang chuẩn bị...")
        self.status_label.setObjectName("loadingStatus")
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(12)
        layout.addWidget(title_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        self.setStyleSheet(
            """
            QDialog {
                background: #ffffff;
            }
            QLabel#loadingTitle {
                color: #17212b;
                font-size: 13pt;
                font-weight: 700;
            }
            QLabel#loadingStatus {
                color: #667085;
            }
            QProgressBar {
                min-height: 12px;
                border: 0;
                border-radius: 6px;
                background: #e5eaf0;
                color: #344054;
                text-align: center;
            }
            QProgressBar::chunk {
                background: #156da8;
                border-radius: 6px;
            }
            """
        )

    @Slot(str)
    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    @Slot(int, int)
    def set_progress(self, received: int, total: int) -> None:
        if total <= 0:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setTextVisible(False)
            return
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(min(received, total))
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
