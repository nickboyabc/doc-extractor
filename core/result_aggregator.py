import pandas as pd
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

class ResultAggregator:
    """结果汇总器"""

    def __init__(self):
        self.results: List[Dict[str, Any]] = []
        self._output_file: Optional[Path] = None
        self._output_dir: Optional[Path] = None

    def set_output_dir(self, output_dir: Path):
        """设置输出目录"""
        self._output_dir = output_dir

    def get_output_file(self) -> Optional[Path]:
        """获取当前输出文件路径（用于最后确认）"""
        return self._output_file

    def add_result(self, source_file: str, data: Dict[str, Any], file_type: str):
        """添加一条识别结果"""
        # 如果数据已经是扁平结构（包含源文件字段），直接添加
        if isinstance(data, dict) and "源文件" in data:
            record = data.copy()
            record["文件类型"] = file_type
            record["处理时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.results.append(record)
            return

        # 否则构建记录
        record = {
            "源文件": source_file,
            "文件类型": file_type,
            "处理时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        # 合并data到record
        record.update(data)
        self.results.append(record)

    def add_table_rows(self, rows: List[Dict[str, Any]]):
        """添加表格数据行（表格模式专用）"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for row in rows:
            record = row.copy()
            record["文件类型"] = "表格数据"
            record["处理时间"] = timestamp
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

    def save_incremental(self) -> Optional[Path]:
        """增量保存：将当前结果写入Excel（每处理完一个文件调用）"""
        if not self.results:
            return None

        if not self._output_dir:
            return None

        # 使用固定的输出文件名，便于增量更新
        if not self._output_file:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._output_file = self._output_dir / f"提取结果_{timestamp}.xlsx"

        df = pd.DataFrame(self.results)

        # 调整列顺序：源文件、处理时间、文件类型放前面
        priority_cols = ["源文件", "文件类型", "处理时间"]
        other_cols = [c for c in df.columns if c not in priority_cols]
        df = df[priority_cols + other_cols]

        df.to_excel(self._output_file, index=False)
        return self._output_file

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
