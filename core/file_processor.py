import fitz  # PyMuPDF
import uuid
from pathlib import Path
from dataclasses import dataclass, field
from typing import List
import os

@dataclass
class FileItem:
    """代表一个待处理的文件（可能是PDF或多页PDF转换后的图片组）"""
    original_path: Path
    file_type: str  # "pdf" or "image"
    temp_images: List[Path] = field(default_factory=list)
    file_id: str = field(default_factory=str)

    def __post_init__(self):
        if not self.file_id:
            self.file_id = str(uuid.uuid4())[:8]

class FileProcessor:
    """文件处理器"""

    def __init__(self, temp_dir: Path = None):
        if temp_dir is None:
            self.temp_dir = Path(__file__).parent.parent / "__temp__"
        else:
            self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def scan_directory(self, directory: Path) -> List[FileItem]:
        """扫描目录，返回所有待处理文件"""
        directory = Path(directory)
        files = []

        # 扫描PDF
        for pdf_path in directory.glob("*.pdf"):
            file_item = FileItem(original_path=pdf_path, file_type="pdf")
            files.append(file_item)

        # 扫描图片
        for ext in ["*.jpg", "*.jpeg", "*.png", "*.bmp"]:
            for img_path in directory.glob(ext):
                file_item = FileItem(original_path=img_path, file_type="image")
                files.append(file_item)

        # 按文件名排序，保证顺序
        files.sort(key=lambda x: x.original_path.name)
        return files

    def convert_pdf_to_images(self, pdf_path: Path) -> List[bytes]:
        """将PDF转换为图片字节数据列表"""
        doc = fitz.open(pdf_path)
        images = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            # 使用150 DPI转换
            mat = fitz.Matrix(150/72, 150/72)
            pix = page.get_pixmap(matrix=mat)
            img_data = pix.tobytes("png")
            images.append(img_data)

        doc.close()
        return images

    def cleanup_file(self, file_item: FileItem):
        """清理单个文件的临时图片"""
        for temp_img in file_item.temp_images:
            if temp_img.exists():
                try:
                    temp_img.unlink()
                except Exception:
                    pass
        file_item.temp_images.clear()

    def cleanup_all(self):
        """清理所有临时文件"""
        import shutil
        if self.temp_dir.exists():
            for item in self.temp_dir.iterdir():
                try:
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        shutil.rmtree(item)
                except Exception:
                    pass
