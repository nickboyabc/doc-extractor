import pandas as pd
from pathlib import Path
from typing import List, Dict, Any
from datetime import datetime

class ResultAggregator:
    """结果汇总器"""

    def __init__(self):
        self.results: List[Dict[str, Any]] = []

    def add_result(self, source_file: str, data: Dict[str, Any], file_type: str):
        """添加一条识别结果"""
        record = {
            "源文件": source_file,
            "文件类型": file_type,
            "处理时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        # 合并data到record
        record.update(data)
        self.results.append(record)

    def merge_pdf_results(self, source_file: str, page_results: List[Dict[str, Any]]):
        """合并多页PDF的识别结果"""
        if not page_results:
            return

        merged = {}
        all_keys = set()
        for r in page_results:
            all_keys.update(r.keys())

        for key in all_keys:
            values = [r.get(key, "") for r in page_results if r.get(key) and r.get(key) != "未找到"]
            merged[key] = values[0] if values else "未找到"

        self.add_result(source_file, merged, "PDF")

    def export_to_excel(self, output_dir: Path) -> Path:
        """导出结果到Excel"""
        if not self.results:
            return None

        df = pd.DataFrame(self.results)

        # 调整列顺序：源文件、处理时间、文件类型放前面
        priority_cols = ["源文件", "文件类型", "处理时间"]
        other_cols = [c for c in df.columns if c not in priority_cols]
        df = df[priority_cols + other_cols]

        # 生成文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = output_dir / f"提取结果_{timestamp}.xlsx"

        df.to_excel(output_file, index=False)
        return output_file

    def clear(self):
        """清空结果"""
        self.results.clear()
