#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
测试脚本 - 直接调用避免命令行编码问题
"""
import sys
import os
from pathlib import Path

# 设置UTF-8编码环境变量
os.environ['PYTHONUTF8'] = '1'

# 测试文件夹路径 - 指向父目录的测试用例
TEST_FOLDER = Path(__file__).parent.parent / "测试用例_图片"


def test_text_mode():
    """测试文本模式"""
    from core import ConfigManager, FileProcessor, APIClient, ResultAggregator
    from presets import ANALYZE_PROMPT

    print("=" * 60)
    print("【文本模式测试】")
    print("=" * 60)

    # 加载配置
    config_mgr = ConfigManager()
    config = config_mgr.load_config()

    api_key = config.get("api", {}).get("key", "")
    base_url = config.get("api", {}).get("base_url", "https://coding.dashscope.aliyuncs.com/v1")
    model = config.get("api", {}).get("model", "qwen3.5-plus")
    user_requirement = "提取主要信息"

    # 初始化组件
    file_proc = FileProcessor()
    api_client = APIClient(api_key, base_url, model)
    aggregator = ResultAggregator()

    # 扫描文件
    files = file_proc.scan_directory(TEST_FOLDER)
    if not files:
        print("未找到文件")
        return None

    print(f"找到 {len(files)} 个文件\n")

    # 文本模式
    first_file = files[0]
    print(f"分析文件: {first_file.original_path.name}")

    # 读取图片
    try:
        with open(first_file.original_path, 'rb') as f:
            first_image = f.read()
    except Exception as e:
        print(f"读取失败: {e}")
        return None

    print(f"用户需求: {user_requirement}")

    # 分析文档结构
    print("\n分析文档结构...")
    analysis_result = api_client.extract_single_image(first_image, ANALYZE_PROMPT, "image/png")
    print(f"分析结果: {analysis_result}")

    analysis_fields = analysis_result.get("字段列表", [])
    doc_type_name = analysis_result.get("文档类型", "文档")

    if not analysis_fields:
        print("分析失败")
        return None

    print(f"字段数量: {len(analysis_fields)}")
    print(f"字段列表: {analysis_fields[:10]}...")  # 只显示前10个

    # 构建提取提示词
    fields_str = "\n".join([f"- {f}" for f in analysis_fields])
    extract_prompt = f"""请仔细识别这张{doc_type_name}，提取以下指定字段的信息。

【必须提取的字段】：
{fields_str}

【重要要求】：
1. 严格按照上述字段提取，不要添加或遗漏字段
2. 金额类字段只返回数字，不要包含"元"、"¥"等任何单位符号
3. 如果某个字段在文档中找不到对应值，返回"未找到"
4. 只返回JSON格式，不要其他文字。

【返回格式】：
直接返回JSON对象，key为字段名，value为提取的值。"""

    print(f"\n提取字段数: {len(analysis_fields)}")
    print("=" * 60)
    print("【批量提取】\n")

    # 批量提取
    for idx, file_item in enumerate(files, 1):
        print(f"[{idx}/{len(files)}] {file_item.original_path.name}")

        try:
            with open(file_item.original_path, 'rb') as f:
                img_data = f.read()

            ext = file_item.original_path.suffix.lower()
            mime_type = "image/jpeg" if ext in [".jpg", ".jpeg"] else "image/png"
            result = api_client.extract_single_image(img_data, extract_prompt, mime_type)
            aggregator.add_result(file_item.original_path.name, result, "图片")
            print(f"  提取到 {len(result)} 个字段")

        except Exception as e:
            print(f"  错误: {e}")
            aggregator.add_result(file_item.original_path.name, {"错误": str(e)}, file_item.file_type)

    # 导出Excel
    print(f"\n导出Excel...")
    output_file = aggregator.export_to_excel(TEST_FOLDER)

    if output_file:
        print(f"结果已保存到: {output_file.name}")
        return output_file
    return None


def test_table_mode():
    """测试表格模式"""
    from core import ConfigManager, FileProcessor, APIClient, ResultAggregator
    from presets import ANALYZE_TABLE_PROMPT, TABLE_EXTRACT_PROMPT, TABLE_MATCH_PROMPT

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

    # 初始化组件
    file_proc = FileProcessor()
    api_client = APIClient(api_key, base_url, model)
    aggregator = ResultAggregator()

    # 扫描文件
    files = file_proc.scan_directory(TEST_FOLDER)
    if not files:
        print("未找到文件")
        return None

    print(f"找到 {len(files)} 个文件\n")

    # 表格模式
    first_file = files[0]
    print(f"分析文件: {first_file.original_path.name}")

    # 读取图片
    try:
        with open(first_file.original_path, 'rb') as f:
            first_image = f.read()
    except Exception as e:
        print(f"读取失败: {e}")
        return None

    print(f"用户需求: {user_requirement}")

    # 分析表格结构
    print("\n分析表格结构...")
    analysis_result = api_client.extract_single_image(first_image, ANALYZE_TABLE_PROMPT, "image/png")
    print(f"分析结果: {analysis_result}")

    table_headers = analysis_result.get("表头", [])
    if not table_headers:
        print("未检测到表头")
        return None

    print(f"检测到表头 ({len(table_headers)} 列): {table_headers}")

    # AI匹配列
    print("\n字段匹配...")
    headers_str = "、".join(table_headers)
    match_prompt = f"""你是字段匹配专家。用户想要从这份表格中提取数据，但用户使用的是口语化、自然语言的描述。

【用户需求】：{user_requirement}
【表格实际可用列】：{headers_str}

请仔细分析用户需求，理解其真实意图，然后匹配到最合适的实际列。

匹配规则：
- "金额"、"钱"、"价格"、"费用"、"付款" → 匹配所有与金额/钱相关的列
- "日期"、"时间"、"什么时候" → 匹配所有与日期相关的列
- "完整全面"、"尽可能完整"、"所有字段"、"全部信息" → 返回所有列
- "主要信息"、"核心信息"、"关键信息" → 返回最重要的列（如金额、日期、名称等）

【重要约束】：
1. 如果用户描述模糊或要求"完整全面"，应返回所有列
2. 只返回表格中实际存在的列名，不要臆造列名
3. 返回的列名必须与【表格实际可用列】中的名称完全一致

输出格式（只返回JSON）：
{{
    "matched_columns": ["列1", "列2", ...]  // 必须是存在的列名
}}

只返回JSON，不要其他文字。"""

    try:
        match_result = api_client.extract_single_image(first_image, match_prompt, "image/png")
        matched_columns = match_result.get("matched_columns", [])
        if matched_columns:
            matched_columns = [c for c in matched_columns if c in table_headers]
        if not matched_columns:
            matched_columns = table_headers
    except Exception as e:
        print(f"AI匹配失败: {e}")
        matched_columns = table_headers

    print(f"匹配结果: {matched_columns}")
    print(f"共 {len(matched_columns)} 列")

    print("=" * 60)
    print("【批量提取】\n")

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

            # 每次循环增加页码
            page_count += 1

            extract_prompt = TABLE_EXTRACT_PROMPT(
                ", ".join(table_headers),
                page_count,
                matched_columns
            )
            # 使用更精确的占位符替换方式
            extract_prompt = extract_prompt.replace("<<FILENAME>>", file_item.original_path.name)

            result = api_client.extract_single_image(img_data, extract_prompt, mime_type)

            if isinstance(result, list):
                print(f"  提取到 {len(result)} 行数据")
                all_rows.extend(result)
            else:
                print(f"  结果格式异常: {type(result)}, result={result}")

        except Exception as e:
            print(f"  错误: {e}")

    # 合并到aggregator
    print(f"\n共提取 {len(all_rows)} 行数据")
    for row in all_rows:
        aggregator.add_result(row.get("源文件", "未知"), row, "表格数据")

    # 导出Excel
    print(f"\n导出Excel...")
    output_file = aggregator.export_to_excel(TEST_FOLDER)

    if output_file:
        print(f"结果已保存到: {output_file.name}")
        return output_file
    return None


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("文档提取器 - 迭代测试")
    print("=" * 60 + "\n")

    # 测试文本模式
    result1 = test_text_mode()
    print("\n")

    # 测试表格模式
    result2 = test_table_mode()
    print("\n")

    print("=" * 60)
    print("测试完成")
    print("=" * 60)
