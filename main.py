#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文档内容提取器 - 主入口
支持GUI模式和命令行模式
"""

import sys
import os
import argparse
from pathlib import Path

# 设置UTF-8编码环境变量
os.environ['PYTHONUTF8'] = '1'


def run_cli(args):
    """命令行模式 - 支持发票、文本、表格三种模式"""
    from core import ConfigManager, FileProcessor, APIClient, ResultAggregator
    from presets import INVOICE_PROMPT, ANALYZE_PROMPT, ANALYZE_TABLE_PROMPT, TABLE_EXTRACT_PROMPT, TABLE_MATCH_PROMPT

    folder = Path(args.folder)
    if not folder.exists():
        print(f"错误：文件夹不存在 {folder}")
        return 1

    # 加载配置
    config_mgr = ConfigManager()
    config = config_mgr.load_config()

    api_key = args.api_key or config.get("api", {}).get("key", "")
    if not api_key:
        print("错误：未提供 API Key，请使用 --api-key 参数或配置 config.json")
        return 1

    base_url = config.get("api", {}).get("base_url", "https://coding.dashscope.aliyuncs.com/v1")
    model = config.get("api", {}).get("model", "qwen3.5-plus")
    user_requirement = args.prompt or "提取主要信息"
    doc_type = args.type

    print(f"=" * 60)
    print(f"文档内容提取器 - 命令行模式")
    print(f"=" * 60)
    print(f"文件夹: {folder}")
    print(f"类型: {doc_type}")
    print(f"模型: {model}")
    print(f"=" * 60)

    # 初始化组件
    file_proc = FileProcessor()
    api_client = APIClient(api_key, base_url, model)
    aggregator = ResultAggregator()

    # 扫描文件
    files = file_proc.scan_directory(folder)
    if not files:
        print("未找到任何PDF或图片文件")
        return 0

    total = len(files)
    print(f"找到 {total} 个文件\n")

    # 发票类型直接提取
    if doc_type == "invoice":
        print("使用内置发票提示词直接提取...")
        for idx, file_item in enumerate(files, 1):
            print(f"[{idx}/{total}] {file_item.original_path.name}")
            try:
                if file_item.file_type == "pdf":
                    image_data_list = file_proc.convert_pdf_to_images(file_item.original_path)
                    page_results = []
                    for i, img_data in enumerate(image_data_list):
                        result = api_client.extract_single_image(img_data, INVOICE_PROMPT)
                        page_results.append(result)
                    aggregator.merge_pdf_results(file_item.original_path.name, page_results)
                else:
                    with open(file_item.original_path, 'rb') as f:
                        img_data = f.read()
                    result = api_client.extract_single_image(img_data, INVOICE_PROMPT, "image/jpeg")
                    aggregator.add_result(file_item.original_path.name, result, "图片")
                print("  完成")
            except Exception as e:
                print(f"  错误: {e}")
                aggregator.add_result(file_item.original_path.name, {"错误": str(e)}, file_item.file_type)

    elif doc_type == "table":
        # 表格模式
        print("=" * 60)
        print("【表格模式】分析表格结构")

        first_file = files[0]
        print(f"分析文件: {first_file.original_path.name}")

        # 读取第一张图片
        try:
            if first_file.file_type == "pdf":
                image_data_list = file_proc.convert_pdf_to_images(first_file.original_path)
                first_image = image_data_list[0]
                first_images = image_data_list
            else:
                with open(first_file.original_path, 'rb') as f:
                    first_image = f.read()
                first_images = [first_image]
        except Exception as e:
            print(f"读取文件失败: {e}")
            first_images = []

        # 清理用户需求前缀
        clean_requirement = user_requirement.strip()
        if clean_requirement.startswith("提取"):
            clean_requirement = clean_requirement[2:].strip()
        print(f"用户需求: {clean_requirement}")

        if first_image:
            # 分析表格结构
            print("分析表格结构...")
            analysis_result = api_client.extract_single_image(first_image, ANALYZE_TABLE_PROMPT, "image/png")
            print(f"分析结果: {analysis_result}")

            is_table = analysis_result.get("是表格", False)
            if not is_table:
                print("警告：文件可能不是表格格式，继续处理...")

            table_headers = analysis_result.get("表头", [])
            if not table_headers:
                print("未检测到表头，将从数据推断")
                table_headers = [f"列{i+1}" for i in range(10)]  # 默认10列

            print(f"检测到表头 ({len(table_headers)} 列): {table_headers}")

            # AI匹配：用户需求 + 实际表头 → 决定提取哪些列
            print(f"\n【字段匹配】")
            matched_columns = match_table_columns_with_ai(
                api_client, clean_requirement, table_headers, first_image
            )
            print(f"匹配结果: {matched_columns}")

            print("=" * 60)
            print(f"【开始提取表格数据】共 {len(matched_columns)} 列\n")

            # 提取数据
            file_results = []
            page_count = 0

            # 第一个文件的每一页
            for img_idx, img_data in enumerate(first_images, 1):
                page_count += 1
                print(f"[{1}/{total}] {first_file.original_path.name} 第{page_count}页")

                mime_type = "image/png" if first_file.file_type == "pdf" else "image/jpeg"
                extract_prompt = TABLE_EXTRACT_PROMPT(
                    ", ".join(table_headers),
                    page_count,
                    matched_columns
                )
                extract_prompt = extract_prompt.replace("<<FILENAME>>", first_file.original_path.name)

                try:
                    result = api_client.extract_single_image(img_data, extract_prompt, mime_type)
                    print(f"  提取到 {len(result) if isinstance(result, list) else 0} 行数据")
                    if isinstance(result, list):
                        file_results.extend(result)
                except Exception as e:
                    print(f"  提取失败: {e}")

            # 后续文件的每一页
            for file_idx, file_item in enumerate(files[1:], 2):
                print(f"[{file_idx}/{total}] {file_item.original_path.name}")

                try:
                    if file_item.file_type == "pdf":
                        image_data_list = file_proc.convert_pdf_to_images(file_item.original_path)
                    else:
                        with open(file_item.original_path, 'rb') as f:
                            image_data_list = [f.read()]

                    for page_idx, img_data in enumerate(image_data_list, 1):
                        page_count += 1
                        print(f"  第{page_count}页...")

                        mime_type = "image/png" if file_item.file_type == "pdf" else "image/jpeg"
                        extract_prompt = TABLE_EXTRACT_PROMPT(
                            ", ".join(table_headers),
                            page_count,
                            matched_columns
                        )
                        extract_prompt = extract_prompt.replace("<<FILENAME>>", file_item.original_path.name)

                        result = api_client.extract_single_image(img_data, extract_prompt, mime_type)
                        print(f"  提取到 {len(result) if isinstance(result, list) else 0} 行数据")
                        if isinstance(result, list):
                            file_results.extend(result)

                except Exception as e:
                    print(f"  错误: {e}")

            # 合并到aggregator
            print(f"\n共提取 {len(file_results)} 行数据")
            aggregator.add_table_rows(file_results)

        else:
            print("无法读取图片，退出")
            return 1

    else:
        # 文本模式（原来的"其他"）
        print("=" * 60)
        print("【文本模式】分析文档结构")

        first_file = files[0]
        print(f"分析文件: {first_file.original_path.name}")

        # 读取第一张图片
        try:
            if first_file.file_type == "pdf":
                image_data_list = file_proc.convert_pdf_to_images(first_file.original_path)
                first_image = image_data_list[0]
            else:
                with open(first_file.original_path, 'rb') as f:
                    first_image = f.read()
        except Exception as e:
            print(f"读取文件失败: {e}")
            first_image = None

        # 清理用户需求前缀
        clean_requirement = user_requirement.strip()
        if clean_requirement.startswith("提取"):
            clean_requirement = clean_requirement[2:].strip()
        print(f"用户需求: {clean_requirement}")

        if first_image:
            # 分析第一张图片获取文档结构
            analysis_result = api_client.extract_single_image(first_image, ANALYZE_PROMPT, "image/png")
            print(f"分析结果: {analysis_result}")

            analysis_fields = analysis_result.get("字段列表", [])
            doc_type_name = analysis_result.get("文档类型", "文档")

            if analysis_fields:
                # AI语义匹配
                print(f"\n【字段匹配】")
                matched_fields = match_fields_with_ai(
                    api_client, clean_requirement, analysis_fields, doc_type_name, first_image
                )
                print(f"匹配结果: {matched_fields}")

                # 构建提取提示词
                fields_str = "\n".join([f"- {f}" for f in matched_fields])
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

                print(f"\n共 {len(matched_fields)} 个提取字段")
                print("=" * 60)
                print("【第二步】批量提取...\n")
            else:
                extract_prompt = f"请从这张{doc_type_name}中提取信息：{clean_requirement}"
                print("分析结果为空，使用用户需求构建提示词")
        else:
            extract_prompt = f"请提取文档中的关键信息：{clean_requirement}"

        # 批量提取
        for idx, file_item in enumerate(files, 1):
            print(f"[{idx}/{total}] {file_item.original_path.name}")

            try:
                if file_item.file_type == "pdf":
                    print("  PDF转图片...")
                    image_data_list = file_proc.convert_pdf_to_images(file_item.original_path)
                    print(f"  共 {len(image_data_list)} 页")

                    page_results = []
                    for i, img_data in enumerate(image_data_list):
                        print(f"  识别第 {i+1} 页...")
                        result = api_client.extract_single_image(img_data, extract_prompt)
                        page_results.append(result)

                    aggregator.merge_pdf_results(file_item.original_path.name, page_results)
                    print("  多页已合并为1条记录")
                else:
                    with open(file_item.original_path, 'rb') as f:
                        img_data = f.read()

                    ext = file_item.original_path.suffix.lower()
                    mime_type = "image/jpeg" if ext in [".jpg", ".jpeg"] else "image/png"
                    result = api_client.extract_single_image(img_data, extract_prompt, mime_type)
                    aggregator.add_result(file_item.original_path.name, result, "图片")

                print("  完成")

            except Exception as e:
                print(f"  错误: {e}")
                aggregator.add_result(file_item.original_path.name, {"错误": str(e)}, file_item.file_type)

    # 导出Excel
    print(f"\n正在导出Excel...")
    output_file = aggregator.export_to_excel(folder)

    if output_file:
        print(f"结果已保存到: {output_file}")
        return 0
    else:
        print("没有可导出的结果")
        return 1


def match_fields_with_ai(api_client, user_requirement, real_fields, doc_type, image_data):
    """调用AI进行字段语义匹配"""
    real_fields_str = "、".join(real_fields)

    match_prompt = f"""你是字段匹配专家。用户想要从这份{doc_type}中提取信息，但用户使用的是口语化，自然语言的描述。

【用户的口语化描述】：{user_requirement}
【文档实际可用字段】：{real_fields_str}

请仔细分析用户的描述，理解其真实意图，然后匹配到最合适的实际字段。

匹配示例：
- "付款方" → "付款单位" 或 "付款方名称"
- "收款方" → "收款单位" 或 "收款方名称"
- "总金额"、"金额" → "合计金额" 或 "审批金额" 或 "结算金额"
- "日期" → "日期" 或 "开票日期" 等包含日期的字段
- "完整全面"、"尽可能完整" → 返回所有关键业务字段

注意：
1. 一个用户需求可能对应多个实际字段
2. 如果用户描述模糊或要求"完整全面"，应返回所有关键业务字段
3. 如果确实无法匹配，返回用户描述中明确提到的关键词

输出格式（只返回JSON）：
{{
    "matched_fields": ["字段1", "字段2", ...]
}}

只返回JSON，不要其他文字。"""

    try:
        result = api_client.extract_single_image(image_data, match_prompt, "image/png")
        matched_fields = result.get("matched_fields", [])

        if matched_fields:
            # 过滤，只保留在 real_fields 中存在的字段
            valid_fields = [f for f in matched_fields if f in real_fields]
            if valid_fields:
                return valid_fields
    except Exception as e:
        print(f"AI匹配失败: {e}")

    # 降级：返回所有字段
    print("AI匹配降级，返回所有分析出的字段")
    return real_fields


def match_table_columns_with_ai(api_client, user_requirement, table_headers, image_data):
    """调用AI进行表格列字段匹配"""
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
- "项目"、"名称"、"摘要" → 匹配相关名称类列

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
        result = api_client.extract_single_image(image_data, match_prompt, "image/png")
        matched_columns = result.get("matched_columns", [])

        if matched_columns:
            # 过滤，只保留在 table_headers 中存在的列
            valid_columns = [c for c in matched_columns if c in table_headers]
            if valid_columns:
                return valid_columns
    except Exception as e:
        print(f"AI匹配失败: {e}")

    # 降级：返回所有列
    print("AI匹配降级，返回所有表头列")
    return table_headers


def main():
    parser = argparse.ArgumentParser(
        description="文档内容提取器 - 批量识别文档中的信息",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument(
        '-f', '--folder',
        type=str,
        help='待处理文件夹路径'
    )
    parser.add_argument(
        '-p', '--prompt',
        type=str,
        default='提取主要信息',
        help='提取提示词（默认：提取主要信息）'
    )
    parser.add_argument(
        '-k', '--api-key',
        type=str,
        help='API Key（可选，从config.json读取）'
    )
    parser.add_argument(
        '-t', '--type',
        type=str,
        choices=['invoice', 'text', 'table'],
        default='text',
        help='文档类型：invoice(发票) / text(文本) / table(表格)'
    )
    parser.add_argument(
        '--gui',
        action='store_true',
        help='启动GUI模式（默认）'
    )

    args = parser.parse_args()

    # 如果没有参数或指定了 --gui，启动GUI
    if args.gui or not any([args.folder]):
        from PyQt5.QtWidgets import QApplication
        from ui.main_window import MainWindow

        app = QApplication(sys.argv)
        app.setStyle('Fusion')

        window = MainWindow()
        window.show()

        sys.exit(app.exec_())
    else:
        # 命令行模式
        if not args.folder:
            print("错误：命令行模式需要指定 --folder 参数")
            parser.print_help()
            return 1

        sys.exit(run_cli(args))


if __name__ == '__main__':
    main()
