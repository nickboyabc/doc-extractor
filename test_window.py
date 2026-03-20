import os
os.environ['PYTHONUTF8'] = '1'
import sys
sys.path.insert(0, '.')

from PyQt5.QtWidgets import QApplication
app = QApplication([])

from ui.main_window import MainWindow
try:
    w = MainWindow()
    print('SUCCESS: Window created')
    print('Has requirement_group:', hasattr(w, 'requirement_group'))
except Exception as e:
    print('ERROR:', e)
    import traceback
    traceback.print_exc()
