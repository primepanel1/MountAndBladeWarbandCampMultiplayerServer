"""Qt stil sayfaları (QSS)."""


def brand_label() -> str:
    return "color: rgba(154,139,114,180); letter-spacing: 1px; background: transparent;"


def subtitle_label() -> str:
    return "color: #9a8b72; font-style: italic; background: transparent;"


def status_label() -> str:
    return "color: #6e6354; background: transparent;"


def version_label() -> str:
    return "color: rgba(110,99,84,120); background: transparent;"


def link_separator() -> str:
    return "color: rgba(110,99,84,140); background: transparent;"


def overlay_transparent() -> str:
    return "background: transparent;"


def profile_hub_root() -> str:
    return "background-color: #160f0a;"


def profile_title() -> str:
    return "color: #f5e6b8; background: transparent; letter-spacing: 4px;"


def character_name_input() -> str:
    return """
        QLineEdit {
            background: rgba(8, 6, 4, 140);
            color: #f0e6d2;
            border: none;
            border-bottom: 1px solid rgba(212, 175, 55, 100);
            padding: 4px 6px;
            letter-spacing: 1px;
        }
        QLineEdit:focus { border-bottom: 1px solid rgba(212, 175, 55, 200); }
    """


def settings_title() -> str:
    return "color: #d4af37; background: transparent;"


def settings_field_label() -> str:
    return "color: #9a8b72; font-size: 9px; letter-spacing: 1.5px; background: transparent;"


def settings_line_edit() -> str:
    return """
        QLineEdit {
            background: rgba(8, 6, 4, 160);
            color: #f0e6d2;
            border: none;
            border-bottom: 1px solid rgba(212, 175, 55, 120);
            padding: 10px 4px;
            font-size: 12px;
            letter-spacing: 0.5px;
        }
        QLineEdit:focus { border-bottom: 1px solid rgba(212, 175, 55, 220); }
    """


def dialog_buttons() -> str:
    return (
        "QPushButton { color: #d4af37; background: transparent; border: none; padding: 8px; }"
        "QPushButton:hover { color: #f5e6b8; }"
    )


def music_checkbox() -> str:
    return (
        "QCheckBox { color: #9a8b72; spacing: 8px; background: transparent; }"
        "QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #8b6914; }"
        "QCheckBox::indicator:checked { background: #4a3820; }"
    )


def volume_slider() -> str:
    return (
        "QSlider::groove:horizontal { height: 2px; background: #3d2e1c; }"
        "QSlider::handle:horizontal { width: 10px; margin: -5px 0; background: #d4af37; }"
        "QSlider::sub-page:horizontal { background: #8b6914; }"
    )


def volume_value_label() -> str:
    return "color: #d4af37; min-width: 28px; background: transparent;"


def inventory_list() -> str:
    return """
        QListWidget {
            background: transparent;
            border: none;
            outline: none;
            color: #e8dcc8;
            padding: 2px 0;
        }
        QListWidget::item {
            background: transparent;
            border: none;
            padding: 5px 8px;
            margin: 1px 0;
        }
        QListWidget::item:selected {
            background: rgba(212, 175, 55, 38);
            color: #f5e6b8;
        }
        QListWidget::item:hover {
            background: rgba(212, 175, 55, 18);
        }
    """


def inventory_scroll() -> str:
    return """
        QScrollArea { background: transparent; border: none; }
        QScrollBar:vertical {
            width: 6px;
            background: transparent;
            margin: 4px 0;
        }
        QScrollBar::handle:vertical {
            background: rgba(212, 175, 55, 90);
            min-height: 24px;
            border-radius: 2px;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    """


def inventory_gold_label() -> str:
    # Litdum / Warband "Money:" — koyu serif, sarı değil
    return "color: #1a1410; background: transparent; letter-spacing: 0.5px;"


def inventory_icon_cell() -> str:
    return """
        QLabel {
            background: transparent;
            border: none;
        }
    """


def inventory_count_badge() -> str:
    return """
        QLabel {
            color: #1a1410;
            font-weight: 600;
            qproperty-alignment: AlignBottom | AlignRight;
            padding: 2px 4px;
            background: transparent;
        }
    """


def inventory_detail() -> str:
    return """
        QLabel {
            color: #1a1410;
            background: transparent;
            padding: 6px 8px;
            border: none;
        }
    """


def settings_combo() -> str:
    return """
        QComboBox {
            background: rgba(8, 6, 4, 160);
            color: #f0e6d2;
            border: none;
            border-bottom: 1px solid rgba(212, 175, 55, 120);
            padding: 8px 8px 8px 4px;
            font-size: 12px;
            min-height: 28px;
        }
        QComboBox:hover { border-bottom: 1px solid rgba(212, 175, 55, 220); }
        QComboBox::drop-down { border: none; width: 22px; }
        QComboBox QAbstractItemView {
            background: #160f0a;
            color: #f0e6d2;
            selection-background-color: rgba(212, 175, 55, 50);
            border: 1px solid rgba(212, 175, 55, 80);
        }
    """


def settings_hint() -> str:
    return "color: #5e5348; font-size: 8px; background: transparent;"
