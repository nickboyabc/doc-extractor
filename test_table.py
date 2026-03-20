#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
表格模式测试
"""
import sys
import os
from pathlib import Path

os.environ['PYTHONUTF8'] = '1'

# 测试文件夹路径
TEST_FOLDER = Path("C:/Users/jintao/Desktop/文档内容提取器/测试用例_表格")


def test_table_mode():
    """测试表格模式"""
    from core import ConfigManager, FileProcessor, APIClient, ResultAggregator
    from presets import ANALYZE_TABLE_PROMPT, TABLE_EXTRACT_PROMPT

    print("=" * 60)
    print("【表格模式测试】")
    print("=" * 60)

    # 加载配置
    config_mgr = ConfigManager()
    config = config_mgr.load_config()

    api_key = config.get("api", {}).get("key", "")
    base_url = config.get("api", {}).get("base_url", "https://coding.dashscope.aliyuncs.com/v1")
    model = config.get("api", {}).get("model", "qwen3.5-plus")
    user_requirement = "提取主要信息"

    print(f"文件夹: {TEST_FOLDER}")
    print(f"用户需求: {user_requirement}")

    # 初始化组件
    file_proc = FileProcessor()
    api_client = APIClient(api_key, base_url, model)
    aggregator = ResultAggregator()

    # 扫描文件
    files = file_proc.scan_directory(TEST_FOLDER)
    if not files:
        print("未找到文件")
        return

    print(f"找到 {len(files)} 个文件\n")

    # 表格模式
    first_file = files[0]
    print(f"分析文件: {first_file.original_path.name}")

    # 读取图片
    with open(first_file.original_path, 'rb') as f:
        first_image = f.read()

    # 分析表格结构
    print("\n[步骤1] 分析表格结构...")
    analysis_result = api_client.extract_single_image(first_image, ANALYZE_TABLE_PROMPT, "image/png")
    print(f"分析结果: {analysis_result}")

    table_headers = analysis_result.get("表头", [])
    if not table_headers:
        print("未检测到表头，使用默认")
        table_headers = [f"列{i+1}" for i in range(10)]

    print(f"\n检测到表头 ({len(table_headers)} 列): {table_headers}")

    # AI匹配列
    print("\n[步骤2] 字段匹配...")
    headers_str = "、".join(table_headers)
    match_prompt = f"""用户想要从这份表格中提取数据。

【用户需求】：{user_requirement}
【表格实际可用列】：{headers_str}

请仔细分析用户需求，匹配最合适的列。

匹配规则：
- "完整全面"、"所有字段" → 返回所有列
- "主要信息"、"关键信息" → 返回最重要列

输出格式（只返回JSON）：
{{
    "matched_columns": ["列1", "列2", ...]
}}

只返回JSON。"""

    try:
        match_result = api_client.extract_single_image(first_image, match_prompt, "image/png")
        matched_columns = match_result.get("matched_columns", [])
        matched_columns = [c for c in matched_columns if c in table_headers]
    except Exception as e:
        print(f"AI匹配失败: {e}")
        matched_columns = table_headers

    print(f"匹配结果: {matched_columns}")

    print(f"\n共 {len(matched_columns)} 个提取列")
    print("=" * 60)
    print("[步骤3] 批量提取\n")

    # 批量提取
    all_rows = []
    page_count = 0

    for idx, file_item in enumerate(files, 1):
        print(f"[{idx}/{len(files)}] {file_item.original_path.name}")

        try:
            with open(file_item.original_path, 'rb') as f:
                img_data = f.read()

            ext = file_item.original_path.suffix.lower()
            mime_type = "image/jpeg" if ext in [".jpg", ".jpeg"] else "image/png"

            page_count += 1

            extract_prompt = TABLE_EXTRACT_PROMPT(
                ", ".join(table_headers),
                page_count,
                matched_columns
            )
            extract_prompt = extract_prompt.replace("<<FILENAME>>", file_item.original_path.name)

            result = api_client.extract_single_image(img_data, extract_prompt, mime_type)

            if isinstance(result, list):
                print(f"  提取到 {len(result)} 行数据")
                for row in result[:3]:  # 只打印前3行
                    print(f"    {row}")
                all_rows.extend(result)
            else:
                print(f"  结果格式异常: {result}")

        except Exception as e:
            print(f"  错误: {e}")

    # 合并到aggregator
    print(f"\n共提取 {len(all_rows)} 行数据")
    aggregator.add_table_rows(all_rows)

    # 导出Excel
    print(f"\n导出Excel...")
    output_file = aggregator.export_to_excel(TEST_FOLDER)

    if output_file:
        print(f"结果已保存到: {output_file}")
    else:
        print("导出失败")


if __name__ == "__main__":
    test_table_mode()
