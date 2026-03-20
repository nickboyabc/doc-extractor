#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文档内容提取器 - 主入口
批量识别文档（图片、PDF）中的信息并保存到Excel
"""

import sys
import os
from pathlib import Path

# 设置UTF-8编码环境变量
os.environ['PYTHONUTF8'] = '1'


def main():
    from PyQt5.QtWidgets import QApplication
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
