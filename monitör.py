import json
import logging
import platform
import os
import sys
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider,
    QPushButton, QFrame, QComboBox, QMessageBox, QSystemTrayIcon, QMenu,
    QCheckBox, QInputDialog
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QFont, QIcon, QAction, QPixmap, QPainter, QColor, QCloseEvent, QKeySequence, QShortcut
from monitorcontrol import get_monitors

# Log ayarları
logging.basicConfig(
    filename='monitor_control.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"


class DimmerOverlay(QWidget):
    """Tüm ekranı kaplayan, tıklamaya engel olmayan (click-through) ultra-akıcı karartma ve mavi ışık overlay penceresi."""
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.WindowTransparentForInput |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.dim_alpha = 0          # Siyah karartma opaklığı (0 - 195)
        self.blue_light_alpha = 0   # Kehribar renk filtre opaklığı (0 - 125)

        self.update_geometry()

    def update_geometry(self):
        screen = QApplication.primaryScreen()
        if screen:
            self.setGeometry(screen.virtualGeometry())

    def set_overlay_values(self, dim_percent, blue_light_percent):
        self.dim_alpha = int((dim_percent / 100.0) * 195)
        self.blue_light_alpha = int((blue_light_percent / 100.0) * 125)

        if self.dim_alpha > 0 or self.blue_light_alpha > 0:
            self.update_geometry()
            if not self.isVisible():
                self.show()
            self.update()
        else:
            self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        rect = self.rect()

        if self.dim_alpha > 0:
            painter.fillRect(rect, QColor(0, 0, 0, self.dim_alpha))

        if self.blue_light_alpha > 0:
            painter.fillRect(rect, QColor(255, 135, 0, self.blue_light_alpha))


class MonitorWorker(QObject):
    """Monitör DDC/CI donanım işlemlerini arka planda yürüten worker sınıfı."""
    brightness_done = pyqtSignal(bool, str)
    contrast_done = pyqtSignal(bool, str)
    values_fetched = pyqtSignal(bool, dict, str)

    def __init__(self):
        super().__init__()
        self.monitors = []
        self.refresh_monitors()

    def refresh_monitors(self):
        try:
            self.monitors = list(get_monitors())
        except Exception as e:
            logging.error(f"Monitörler taranırken hata: {e}")
            self.monitors = []

    def set_brightness(self, monitor_idx, value):
        if not self.monitors or monitor_idx >= len(self.monitors):
            self.brightness_done.emit(False, "Geçersiz monitör indeksi.")
            return

        try:
            with self.monitors[monitor_idx] as monitor:
                monitor.set_luminance(value)
            logging.info(f"Monitör {monitor_idx + 1} Parlaklık -> {value}")
            self.brightness_done.emit(True, "")
        except Exception as e:
            err = f"DDC/CI Parlaklık ayarlanamadı: {e}"
            logging.error(err)
            self.brightness_done.emit(False, err)

    def set_contrast(self, monitor_idx, value):
        if not self.monitors or monitor_idx >= len(self.monitors):
            self.contrast_done.emit(False, "Geçersiz monitör indeksi.")
            return

        try:
            with self.monitors[monitor_idx] as monitor:
                monitor.set_contrast(value)
            logging.info(f"Monitör {monitor_idx + 1} Kontrast -> {value}")
            self.contrast_done.emit(True, "")
        except Exception as e:
            err = f"DDC/CI Kontrast ayarlanamadı: {e}"
            logging.error(err)
            self.contrast_done.emit(False, err)

    def get_values(self, monitor_idx):
        if not self.monitors or monitor_idx >= len(self.monitors):
            self.values_fetched.emit(False, {}, "Monitör bulunamadı.")
            return

        res = {}
        err_msg = ""
        try:
            with self.monitors[monitor_idx] as monitor:
                try:
                    res['brightness'] = monitor.get_luminance()
                except Exception as e:
                    err_msg += f"Parlaklık okunamadı ({e}). "
                try:
                    res['contrast'] = monitor.get_contrast()
                except Exception as e:
                    err_msg += f"Kontrast okunamadı ({e}). "
            self.values_fetched.emit(True, res, err_msg)
        except Exception as e:
            logging.error(f"Monitör erişim hatası: {e}")
            self.values_fetched.emit(False, {}, str(e))


class MonitorControlApp(QWidget):
    sig_set_brightness = pyqtSignal(int, int)
    sig_set_contrast = pyqtSignal(int, int)
    sig_get_values = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        if platform.system() not in ['Windows', 'Linux']:
            QMessageBox.warning(self, "Uyarı", "Bu uygulama yalnızca Windows ve Linux'ta tam desteklidir.")

        # Arka Plan Thread Yapılandırması
        self.worker_thread = QThread()
        self.worker = MonitorWorker()
        self.worker.moveToThread(self.worker_thread)

        self.sig_set_brightness.connect(self.worker.set_brightness)
        self.sig_set_contrast.connect(self.worker.set_contrast)
        self.sig_get_values.connect(self.worker.get_values)

        self.worker.brightness_done.connect(self.on_brightness_done)
        self.worker.contrast_done.connect(self.on_contrast_done)
        self.worker.values_fetched.connect(self.on_values_fetched)

        self.worker_thread.start()

        # Yazılımsal Dimmer & Mavi Işık Overlay Katmanı
        self.overlay = DimmerOverlay()
        self.hardware_supported = True

        # Debounce Zamanlayıcıları
        self.brightness_timer = QTimer()
        self.brightness_timer.setSingleShot(True)
        self.brightness_timer.timeout.connect(self.send_brightness_command)

        self.contrast_timer = QTimer()
        self.contrast_timer.setSingleShot(True)
        self.contrast_timer.timeout.connect(self.send_contrast_command)

        # Varsayılan Hazır Profiller
        self.presets = {
            "☀️ Gündüz": {"brightness": 50, "contrast": 50, "blue_light": 0, "sw_dim": 0},
            "🎮 Oyun": {"brightness": 90, "contrast": 80, "blue_light": 0, "sw_dim": 0},
            "💻 Kodlama": {"brightness": 65, "contrast": 55, "blue_light": 25, "sw_dim": 0},
            "🎬 Sinema": {"brightness": 75, "contrast": 70, "blue_light": 15, "sw_dim": 0},
            "🌙 Gece Okuma": {"brightness": 20, "contrast": 30, "blue_light": 70, "sw_dim": 20}
        }

        self.initUI()
        self.setup_shortcuts()
        self.create_tray_icon()
        self.setup_scheduler()
        self.load_settings()

    def create_app_icon(self):
        """Ultra-Modern neon degradeli uygulama ikonu."""
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Dış Halka Glow
        painter.setBrush(QColor(0, 242, 254, 40))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(2, 2, 60, 60)

        # Çekirdek Daire
        painter.setBrush(QColor(0, 198, 255))
        painter.drawEllipse(10, 10, 44, 44)

        # İç Güneş/Ay Simgesi
        painter.setBrush(QColor(15, 17, 26))
        painter.drawEllipse(22, 22, 20, 20)

        painter.end()
        return QIcon(pixmap)

    def initUI(self):
        self.setWindowTitle('MONITOR STUDIO PRO')
        self.setWindowIcon(self.create_app_icon())
        self.setGeometry(450, 140, 580, 740)

        # Ultra-Modern Dark Theme CSS (Glassmorphism & Cyber Glow Aesthetics)
        self.setStyleSheet("""
            QWidget {
                background-color: #0B0D14;
                color: #E2E8F0;
                font-family: 'Segoe UI', 'Inter', sans-serif;
                font-size: 13px;
            }
            
            /* Kartlar */
            QFrame.card {
                background-color: #131722;
                border: 1px solid #1E2436;
                border-radius: 16px;
                padding: 14px;
            }
            QFrame.card:hover {
                border: 1px solid #2B334D;
            }

            /* Başlıklar */
            QLabel.card-title {
                color: #00F2FE;
                font-size: 13px;
                font-weight: bold;
                letter-spacing: 0.5px;
            }

            /* Custom Sliders */
            QSlider::groove:horizontal {
                height: 7px;
                background: #1C2233;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00C6FF, stop:1 #0072FF);
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #FFFFFF;
                border: 2px solid #00F2FE;
                width: 18px;
                height: 18px;
                margin: -6px 0;
                border-radius: 9px;
            }
            QSlider::handle:horizontal:hover {
                background: #00F2FE;
                border: 2px solid #FFFFFF;
            }

            /* Mavi Işık Slider Özel Rengi */
            QSlider::sub-page:horizontal#blue_light_slider {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFB74D, stop:1 #FF7043);
            }

            /* Butonlar */
            QPushButton {
                background-color: #1A2030;
                color: #CBD5E1;
                border: 1px solid #2A344D;
                border-radius: 10px;
                padding: 9px 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #242D45;
                color: #FFFFFF;
                border-color: #00F2FE;
            }
            QPushButton:pressed {
                background-color: #0F1524;
            }

            /* Primer Gradient Buton */
            QPushButton#primary_btn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00C6FF, stop:1 #0072FF);
                color: #FFFFFF;
                border: none;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton#primary_btn:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00D4FF, stop:1 #0082FF);
            }

            /* Profil Çipleri (Pill Buttons) */
            QPushButton.chip-btn {
                background-color: #161C2C;
                color: #94A3B8;
                border: 1px solid #232D45;
                border-radius: 18px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton.chip-btn:hover {
                background-color: #202940;
                color: #F8FAFC;
                border-color: #00F2FE;
            }

            /* Dropdown */
            QComboBox {
                background-color: #161C2C;
                color: #F8FAFC;
                border: 1px solid #26334F;
                border-radius: 8px;
                padding: 7px 12px;
            }
            QComboBox:hover {
                border-color: #00F2FE;
            }

            /* Checkbox */
            QCheckBox {
                color: #CBD5E1;
            }
            QCheckBox::indicator {
                width: 17px;
                height: 17px;
                border-radius: 5px;
                border: 1px solid #00F2FE;
                background: #161C2C;
            }
            QCheckBox::indicator:checked {
                background: #00C6FF;
            }
        """)

        main_layout = QVBoxLayout()
        main_layout.setSpacing(12)
        main_layout.setContentsMargins(18, 18, 18, 18)

        # 1. HEADER & MOD ROZETİ
        header_layout = QHBoxLayout()
        
        title_box = QVBoxLayout()
        app_title = QLabel('MONITOR STUDIO')
        app_title.setFont(QFont('Segoe UI', 18, QFont.Weight.Bold))
        app_title.setStyleSheet('color: #FFFFFF; letter-spacing: 1px;')
        
        app_subtitle = QLabel('Akıllı Donanımsal & Yazılımsal Ekran Yöneticisi')
        app_subtitle.setStyleSheet('color: #64748B; font-size: 11px;')
        title_box.addWidget(app_title)
        title_box.addWidget(app_subtitle)

        self.mode_badge = QLabel('⚡ DDC/CI Donanımsal')
        self.mode_badge.setStyleSheet('background-color: #064E3B; color: #34D399; border-radius: 12px; padding: 6px 12px; font-weight: bold; font-size: 11px;')

        header_layout.addLayout(title_box)
        header_layout.addStretch()
        header_layout.addWidget(self.mode_badge)
        main_layout.addLayout(header_layout)

        # --- TÜM SLIDER VE WIDGET'LARI ÖNCE OLUŞTUR ---
        self.brightness_label = QLabel('☀️ Parlaklık')
        self.brightness_value_badge = QLabel('50%')
        self.brightness_value_badge.setStyleSheet('color: #00F2FE; font-weight: bold; font-size: 13px;')
        self.brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self.brightness_slider.setMinimum(0)
        self.brightness_slider.setMaximum(100)
        self.brightness_slider.setValue(50)
        self.brightness_slider.valueChanged.connect(self.on_brightness_slider_changed)

        self.contrast_label = QLabel('🌗 Kontrast')
        self.contrast_value_badge = QLabel('50%')
        self.contrast_value_badge.setStyleSheet('color: #00F2FE; font-weight: bold; font-size: 13px;')
        self.contrast_slider = QSlider(Qt.Orientation.Horizontal)
        self.contrast_slider.setMinimum(0)
        self.contrast_slider.setMaximum(100)
        self.contrast_slider.setValue(50)
        self.contrast_slider.valueChanged.connect(self.on_contrast_slider_changed)

        self.blue_light_label = QLabel('🌙 Mavi Işık Filtresi (Gece Işığı)')
        self.blue_light_kelvin_badge = QLabel('6500K (Kapalı)')
        self.blue_light_kelvin_badge.setStyleSheet('color: #94A3B8; font-weight: bold; font-size: 12px; background: #1E293B; border-radius: 8px; padding: 3px 8px;')
        self.blue_light_slider = QSlider(Qt.Orientation.Horizontal)
        self.blue_light_slider.setObjectName("blue_light_slider")
        self.blue_light_slider.setMinimum(0)
        self.blue_light_slider.setMaximum(100)
        self.blue_light_slider.setValue(0)
        self.blue_light_slider.valueChanged.connect(self.on_software_filters_changed)

        self.sw_dim_label = QLabel('🕶️ Ekstra Yazılımsal Karartma')
        self.sw_dim_value_badge = QLabel('0%')
        self.sw_dim_value_badge.setStyleSheet('color: #CBD5E1; font-weight: bold; font-size: 12px;')
        self.sw_dim_slider = QSlider(Qt.Orientation.Horizontal)
        self.sw_dim_slider.setMinimum(0)
        self.sw_dim_slider.setMaximum(80)
        self.sw_dim_slider.setValue(0)
        self.sw_dim_slider.valueChanged.connect(self.on_software_filters_changed)

        self.monitor_selector = QComboBox()
        self.populate_monitors()

        # 2. HIZLI PROFİL ÇİPLERİ (CHIP CAROUSEL)
        chip_layout = QHBoxLayout()
        chip_layout.setSpacing(8)
        for preset_name in self.presets.keys():
            btn = QPushButton(preset_name)
            btn.setProperty("class", "chip-btn")
            btn.clicked.connect(lambda checked, name=preset_name: self.apply_preset_by_name(name))
            chip_layout.addWidget(btn)
        main_layout.addLayout(chip_layout)

        # 3. KART 1: DONANIMSAL KONTROLLER
        hw_card = QFrame()
        hw_card.setProperty("class", "card")
        hw_layout = QVBoxLayout()

        hw_title_box = QHBoxLayout()
        hw_title = QLabel('🖥️ MONİTÖR & DONANIM AYARLARI')
        hw_title.setProperty("class", "card-title")
        hw_title_box.addWidget(hw_title)
        hw_title_box.addStretch()
        hw_title_box.addWidget(self.monitor_selector)
        hw_layout.addLayout(hw_title_box)

        hw_layout.addSpacing(10)

        # Parlaklık Row
        b_row = QHBoxLayout()
        b_row.addWidget(self.brightness_label)
        b_row.addStretch()
        b_row.addWidget(self.brightness_value_badge)
        hw_layout.addLayout(b_row)
        hw_layout.addWidget(self.brightness_slider)

        hw_layout.addSpacing(10)

        # Kontrast Row
        c_row = QHBoxLayout()
        c_row.addWidget(self.contrast_label)
        c_row.addStretch()
        c_row.addWidget(self.contrast_value_badge)
        hw_layout.addLayout(c_row)
        hw_layout.addWidget(self.contrast_slider)

        hw_card.setLayout(hw_layout)
        main_layout.addWidget(hw_card)

        # 4. KART 2: YAZILIMSAL FİLTRELER & GECE IŞIĞI
        sw_card = QFrame()
        sw_card.setProperty("class", "card")
        sw_layout = QVBoxLayout()

        sw_title = QLabel('✨ YAZILIMSAL GÖRSEL FİLTRELER')
        sw_title.setProperty("class", "card-title")
        sw_title.setStyleSheet('color: #FFB74D;')
        sw_layout.addWidget(sw_title)

        sw_layout.addSpacing(10)

        # Mavi Işık Kelvin Row
        bl_row = QHBoxLayout()
        bl_row.addWidget(self.blue_light_label)
        bl_row.addStretch()
        bl_row.addWidget(self.blue_light_kelvin_badge)
        sw_layout.addLayout(bl_row)
        sw_layout.addWidget(self.blue_light_slider)

        sw_layout.addSpacing(12)

        # Ekstra Dimmer Row
        dim_row = QHBoxLayout()
        dim_row.addWidget(self.sw_dim_label)
        dim_row.addStretch()
        dim_row.addWidget(self.sw_dim_value_badge)
        sw_layout.addLayout(dim_row)
        sw_layout.addWidget(self.sw_dim_slider)

        sw_card.setLayout(sw_layout)
        main_layout.addWidget(sw_card)

        # 5. KART 3: ZAMANLAYICI & ÖZEL PROFİL
        extra_card = QFrame()
        extra_card.setProperty("class", "card")
        extra_layout = QHBoxLayout()

        self.sched_checkbox = QCheckBox('⏰ Otomatik Gece Modu (20:00 - 07:00)')
        self.sched_checkbox.setFont(QFont('Segoe UI', 10, QFont.Weight.Bold))
        self.sched_checkbox.toggled.connect(self.check_scheduler_now)

        add_custom_btn = QPushButton('➕ Kendi Profilini Ekle')
        add_custom_btn.clicked.connect(self.save_custom_preset)

        extra_layout.addWidget(self.sched_checkbox)
        extra_layout.addStretch()
        extra_layout.addWidget(add_custom_btn)

        extra_card.setLayout(extra_layout)
        main_layout.addWidget(extra_card)

        # 6. ALT AKSİYON BUTONLARI & STATUS BAR
        action_layout = QHBoxLayout()
        
        self.refresh_button = QPushButton('🔄 Monitörü Oku')
        self.refresh_button.clicked.connect(self.get_current_values)

        self.save_button = QPushButton('💾 Tüm Ayarları Kaydet')
        self.save_button.setObjectName("primary_btn")
        self.save_button.clicked.connect(self.save_settings)

        action_layout.addWidget(self.refresh_button)
        action_layout.addWidget(self.save_button)
        main_layout.addLayout(action_layout)

        # Kısayol İpucu Barı
        shortcut_hint = QLabel('⌨️ Hızlı Kısayol: Ctrl + Alt + Up (Parlaklık +) | Ctrl + Alt + Down (Parlaklık -)')
        shortcut_hint.setStyleSheet('color: #475569; font-size: 11px;')
        shortcut_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(shortcut_hint)

        # Durum Etiketi
        self.status_label = QLabel('Hazır')
        self.status_label.setStyleSheet('color: #00F2FE; font-size: 12px; font-weight: bold;')
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(self.status_label)

        self.setLayout(main_layout)

    def setup_shortcuts(self):
        self.sc_up = QShortcut(QKeySequence("Ctrl+Alt+Up"), self)
        self.sc_up.activated.connect(self.shortcut_increase_brightness)

        self.sc_down = QShortcut(QKeySequence("Ctrl+Alt+Down"), self)
        self.sc_down.activated.connect(self.shortcut_decrease_brightness)

    def shortcut_increase_brightness(self):
        new_val = min(100, self.brightness_slider.value() + 10)
        self.brightness_slider.setValue(new_val)
        self.status_label.setText(f"Kısayol: Parlaklık {new_val}% yapıldı.")

    def shortcut_decrease_brightness(self):
        new_val = max(0, self.brightness_slider.value() - 10)
        self.brightness_slider.setValue(new_val)
        self.status_label.setText(f"Kısayol: Parlaklık {new_val}% yapıldı.")

    def setup_scheduler(self):
        self.scheduler_timer = QTimer(self)
        self.scheduler_timer.timeout.connect(self.check_scheduler_now)
        self.scheduler_timer.start(60000)

    def check_scheduler_now(self):
        if not self.sched_checkbox.isChecked():
            return

        now = datetime.now().time()
        night_start = datetime.strptime("20:00", "%H:%M").time()
        night_end = datetime.strptime("07:00", "%H:%M").time()

        is_night = now >= night_start or now < night_end
        if is_night:
            if self.blue_light_slider.value() < 50:
                self.brightness_slider.setValue(20)
                self.contrast_slider.setValue(30)
                self.blue_light_slider.setValue(70)
                self.sw_dim_slider.setValue(20)
                self.status_label.setText("⏰ Otomatik Gece Modu Zamanlayıcı Aktifleşti.")

    def save_custom_preset(self):
        name, ok = QInputDialog.getText(self, "Profil Ekle", "Yeni Profil İsmi (Örn: 🎮 FPS Oyunu):")
        if ok and name.strip():
            self.presets[name.strip()] = {
                "brightness": self.brightness_slider.value(),
                "contrast": self.contrast_slider.value(),
                "blue_light": self.blue_light_slider.value(),
                "sw_dim": self.sw_dim_slider.value()
            }
            self.status_label.setText(f"Yeni profil kaydedildi: {name}")

    def populate_monitors(self):
        self.monitor_selector.clear()
        if not self.worker.monitors:
            self.monitor_selector.addItem("DDC Desteksiz / Yazılımsal Mod")
            self.set_hardware_mode(False)
        else:
            self.set_hardware_mode(True)
            for i in range(len(self.worker.monitors)):
                self.monitor_selector.addItem(f"🖥️ Monitör {i+1}")

    def set_hardware_mode(self, is_hw_supported):
        self.hardware_supported = is_hw_supported
        if is_hw_supported:
            self.mode_badge.setText('⚡ DDC/CI Donanımsal')
            self.mode_badge.setStyleSheet('background-color: #064E3B; color: #34D399; border-radius: 12px; padding: 6px 12px; font-weight: bold; font-size: 11px;')
            if hasattr(self, 'brightness_slider'):
                self.brightness_slider.setEnabled(True)
                self.contrast_slider.setEnabled(True)
        else:
            self.mode_badge.setText('🌙 Yazılımsal Dimmer Modu')
            self.mode_badge.setStyleSheet('background-color: #78350F; color: #FBBF24; border-radius: 12px; padding: 6px 12px; font-weight: bold; font-size: 11px;')

    def create_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.create_app_icon())
        self.tray_icon.setToolTip("MONITOR STUDIO PRO")

        tray_menu = QMenu()

        show_action = QAction("🪟 Göster / Gizle", self)
        show_action.triggered.connect(self.toggle_window_visibility)
        tray_menu.addAction(show_action)

        tray_menu.addSeparator()

        for p_name in self.presets.keys():
            act = QAction(p_name, self)
            act.triggered.connect(lambda checked, name=p_name: self.apply_preset_by_name(name))
            tray_menu.addAction(act)

        tray_menu.addSeparator()

        quit_action = QAction("❌ Çıkış", self)
        quit_action.triggered.connect(self.force_quit)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(lambda *a: self.toggle_window_visibility())
        self.tray_icon.show()

    def apply_preset_by_name(self, name):
        if name in self.presets:
            p = self.presets[name]
            self.brightness_slider.setValue(p.get("brightness", 50))
            self.contrast_slider.setValue(p.get("contrast", 50))
            self.blue_light_slider.setValue(p.get("blue_light", 0))
            self.sw_dim_slider.setValue(p.get("sw_dim", 0))
            self.status_label.setText(f"Profil aktif: {name}")

    def toggle_window_visibility(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.activateWindow()

    def closeEvent(self, event: QCloseEvent):
        if self.tray_icon.isVisible():
            self.hide()
            self.tray_icon.showMessage(
                "MONITOR STUDIO PRO",
                "Uygulama arka planda çalışmaya devam ediyor.",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
            event.ignore()
        else:
            event.accept()

    def force_quit(self):
        self.overlay.close()
        self.worker_thread.quit()
        self.worker_thread.wait()
        QApplication.quit()

    # --- Debounce & Slider Etkileşimi ---
    def on_brightness_slider_changed(self, val):
        self.brightness_value_badge.setText(f"{val}%")
        self.brightness_timer.start(150)

    def on_contrast_slider_changed(self, val):
        self.contrast_value_badge.setText(f"{val}%")
        self.contrast_timer.start(150)

    def on_software_filters_changed(self):
        bl_val = self.blue_light_slider.value()
        sw_dim_val = self.sw_dim_slider.value()

        # Dynamic Kelvin Color Badge (Warm Amber Glow Visualizer)
        if bl_val == 0:
            self.blue_light_kelvin_badge.setText("6500K (Kapalı)")
            self.blue_light_kelvin_badge.setStyleSheet('color: #94A3B8; font-weight: bold; font-size: 12px; background: #1E293B; border-radius: 8px; padding: 3px 8px;')
        else:
            kelvin = int(6500 - (bl_val / 100.0) * 3800)
            self.blue_light_kelvin_badge.setText(f"{bl_val}% ({kelvin}K)")
            self.blue_light_kelvin_badge.setStyleSheet('color: #FFB74D; font-weight: bold; font-size: 12px; background: #331A00; border: 1px solid #FF9800; border-radius: 8px; padding: 3px 8px;')

        self.sw_dim_value_badge.setText(f"{sw_dim_val}%")
        self.overlay.set_overlay_values(sw_dim_val, bl_val)

    def send_brightness_command(self):
        idx = self.monitor_selector.currentIndex()
        val = self.brightness_slider.value()

        if self.hardware_supported and idx >= 0 and self.worker.monitors:
            self.status_label.setText("Donanımsal parlaklık ayarlanıyor...")
            self.sig_set_brightness.emit(idx, val)
        else:
            sw_dim = max(0, 100 - val)
            self.sw_dim_slider.setValue(sw_dim)
            self.status_label.setText("Yazılımsal parlaklık uygulandı.")

    def send_contrast_command(self):
        idx = self.monitor_selector.currentIndex()
        if self.hardware_supported and idx >= 0 and self.worker.monitors:
            val = self.contrast_slider.value()
            self.status_label.setText("Donanımsal kontrast ayarlanıyor...")
            self.sig_set_contrast.emit(idx, val)

    # --- Worker Callback'leri ---
    def on_brightness_done(self, success, err_msg):
        if success:
            self.status_label.setText("Parlaklık donanımsal olarak güncellendi.")
        else:
            self.set_hardware_mode(False)
            self.status_label.setText("DDC/CI desteklenmiyor -> Yazılımsal Dimmer'a geçildi.")
            val = self.brightness_slider.value()
            self.sw_dim_slider.setValue(max(0, 100 - val))

    def on_contrast_done(self, success, err_msg):
        if success:
            self.status_label.setText("Kontrast donanımsal olarak güncellendi.")
        else:
            self.status_label.setText("Kontrast donanımsal olarak desteklenmiyor.")

    def on_values_fetched(self, success, values, err_msg):
        if success:
            if 'brightness' in values:
                self.brightness_slider.blockSignals(True)
                self.brightness_slider.setValue(values['brightness'])
                self.brightness_value_badge.setText(f"{values['brightness']}%")
                self.brightness_slider.blockSignals(False)
            if 'contrast' in values:
                self.contrast_slider.blockSignals(True)
                self.contrast_slider.setValue(values['contrast'])
                self.contrast_value_badge.setText(f"{values['contrast']}%")
                self.contrast_slider.blockSignals(False)
            self.status_label.setText("Monitör değerleri okundu.")
        else:
            self.status_label.setText(f"DDC Okuma Hatası (Yazılımsal Mod Aktif)")

    def get_current_values(self):
        idx = self.monitor_selector.currentIndex()
        if self.hardware_supported and idx >= 0 and self.worker.monitors:
            self.status_label.setText("Monitör değerleri okunuyor...")
            self.sig_get_values.emit(idx)
        else:
            QMessageBox.information(self, "Bilgi", "Monitör DDC/CI desteklemiyor, yazılımsal karartma modundasınız.")

    def save_settings(self):
        settings = {
            'brightness': self.brightness_slider.value(),
            'contrast': self.contrast_slider.value(),
            'selected_monitor': self.monitor_selector.currentIndex(),
            'blue_light': self.blue_light_slider.value(),
            'sw_dim': self.sw_dim_slider.value(),
            'auto_schedule': self.sched_checkbox.isChecked(),
            'custom_presets': self.presets
        }
        try:
            with open('monitor_settings.json', 'w') as f:
                json.dump(settings, f)
            self.status_label.setText("Tüm ayarlar ve profiller kaydedildi.")
            QMessageBox.information(self, "Başarılı", "Ayarlar kaydedildi.")
        except Exception as e:
            logging.error(f"Ayarlar kaydedilemedi: {e}")
            QMessageBox.warning(self, "Hata", f"Ayarlar kaydedilemedi: {e}")

    def load_settings(self):
        try:
            with open('monitor_settings.json', 'r') as f:
                settings = json.load(f)
                b = settings.get('brightness', 50)
                c = settings.get('contrast', 50)
                idx = settings.get('selected_monitor', 0)
                bl = settings.get('blue_light', 0)
                sw = settings.get('sw_dim', 0)
                sched = settings.get('auto_schedule', False)
                cust_p = settings.get('custom_presets', None)

                if cust_p:
                    self.presets = cust_p

                self.brightness_slider.setValue(b)
                self.contrast_slider.setValue(c)
                if idx < self.monitor_selector.count():
                    self.monitor_selector.setCurrentIndex(idx)

                self.blue_light_slider.setValue(bl)
                self.sw_dim_slider.setValue(sw)
                self.sched_checkbox.setChecked(sched)

                self.send_brightness_command()
                self.send_contrast_command()
                self.on_software_filters_changed()
        except FileNotFoundError:
            pass
        except Exception as e:
            logging.error(f"Ayarlar yüklenemedi: {e}")


if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    window = MonitorControlApp()
    window.show()
    sys.exit(app.exec())
