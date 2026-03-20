import sys
import os
from pathlib import Path

# 设置UTF-8编码
os.environ['PYTHONUTF8'] = '1'

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QComboBox,
    QTextEdit, QProgressBar, QFileDialog, QMessageBox,
    QGroupBox, QFormLayout, QRadioButton, QButtonGroup
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from core import ConfigManager, FileProcessor, APIClient, ResultAggregator
from presets import INVOICE_PROMPT, ANALYZE_PROMPT, DEFAULT_EXTRACT_PROMPT


class Worker(QThread):
    """后台处理线程"""
    progress = pyqtSignal(int, int, str)  # current, total, message
    finished = pyqtSignal(bool, str)  # success, message
    log = pyqtSignal(str)  # log message
    analyzed_fields = pyqtSignal(str)  # 分析完成后发送字段列表

    def __init__(self, folder, api_key, base_url, model, doc_type, user_requirement):
        super().__init__()
        self.folder = Path(folder)
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.doc_type = doc_type
        self.user_requirement = user_requirement

    def run(self):
        try:
            self._process()
            self.finished.emit(True, "处理完成！")
        except Exception as e:
            self.finished.emit(False, f"处理失败: {str(e)}")

    def _process(self):
        # 初始化组件
        file_proc = FileProcessor()
        api_client = APIClient(self.api_key, self.base_url, self.model)
        aggregator = ResultAggregator()

        # 扫描文件
        files = file_proc.scan_directory(self.folder)
        if not files:
            self.log.emit("未找到任何PDF或图片文件")
            self.finished.emit(True, "未找到文件")
            return

        total = len(files)
        self.log.emit(f"找到 {total} 个文件")

        # 选择提示词
        if self.doc_type == "invoice":
            prompt = INVOICE_PROMPT
            self._process_files(files, api_client, aggregator, prompt)
        else:
            # 其他类型：先分析第一张图片，再批量提取
            self._process_with_analysis(files, api_client, aggregator, file_proc)

        # 导出Excel
        self.log.emit("正在导出Excel...")
        output_file = aggregator.export_to_excel(self.folder)

        if output_file:
            self.log.emit(f"结果已保存到: {output_file.name}")
            self.progress.emit(total, total, "处理完成")
        else:
            self.log.emit("没有可导出的结果")

    def _process_with_analysis(self, files, api_client, aggregator, file_proc):
        """
        两步处理：先分析结构，再批量提取

        核心逻辑：
        1. 先分析第一张图片获取文档实际字段
        2. 把用户需求（口语化）+ 实际字段 一起发给AI做智能匹配
        3. AI匹配出真实字段名后，再批量提取
        """
        self.log.emit("=" * 60)
        self.log.emit("【第一步】分析文档结构")

        # 获取第一张图片
        first_file = files[0]
        self.log.emit(f"分析文件: {first_file.original_path.name}")

        try:
            if first_file.file_type == "pdf":
                image_data_list = file_proc.convert_pdf_to_images(first_file.original_path)
                first_image = image_data_list[0]
            else:
                with open(first_file.original_path, 'rb') as f:
                    first_image = f.read()
        except Exception as e:
            self.log.emit(f"读取文件失败: {e}")
            first_image = None

        # 直接使用用户原始需求文本，不分割
        user_requirement = self.user_requirement.strip()
        if user_requirement.startswith("提取"):
            user_requirement = user_requirement[2:].strip()
        self.log.emit(f"用户需求: {user_requirement}")

        if first_image:
            # 分析第一张图片获取文档结构
            analysis_result = api_client.extract_single_image(first_image, ANALYZE_PROMPT, "image/png")
            self.log.emit(f"分析结果: {analysis_result}")

            # 提取分析结果中的字段
            analysis_fields = analysis_result.get("字段列表", [])
            doc_type_name = analysis_result.get("文档类型", "文档")

            if analysis_fields:
                # 智能匹配：用户口语化需求 + 实际字段列表 -> AI理解并匹配
                matched_fields = self._match_user_to_real_fields(
                    user_requirement, analysis_fields, doc_type_name
                )
                self.log.emit(f"【匹配结果】: {matched_fields}")

                # 生成提取提示词
                extract_prompt = self._build_extract_prompt_v2(
                    matched_fields, doc_type_name
                )
                self.log.emit(f"\n【生成的提取提示词】")
                self.log.emit(extract_prompt)
                self.log.emit(f"\n共 {len(matched_fields)} 个提取字段")
            else:
                # 分析失败，使用用户需求构建提示词
                extract_prompt = f"请从这张{doc_type_name}中提取信息：{user_requirement}"
                self.log.emit("分析结果为空，使用用户需求构建提示词")

            self.log.emit("=" * 60)
            self.log.emit("【第二步】批量提取...")
        else:
            # 无图片，使用用户需求
            extract_prompt = self._build_extract_prompt(user_fields, [], "文档")
            self.log.emit("=" * 60)
            self.log.emit("【第二步】批量提取...")

        # 批量提取
        self._process_files(files[1:], api_client, aggregator, extract_prompt, files[0], api_client, file_proc)

    def _parse_user_requirement(self, requirement: str) -> list:
        """
        解析用户需求，提取字段列表

        用户可能输入：
        - "提取 日期，收款方 付款方 金额"
        - "日期、收款方、付款方、金额"
        - "甲方乙方、金额、日期"

        Returns:
            字段列表，如 ['日期', '收款方', '付款方', '金额']
        """
        if not requirement:
            return []

        # 移除"提取"前缀
        text = requirement.strip()
        if text.startswith("提取"):
            text = text[2:].strip()

        # 按分隔符分割字段
        # 分隔符优先级：明确的内陆分隔符优先，空格作为最后兜底
        separators = ['、', '，', ',', '；', ';', '\n']

        # 先用内陆分隔符分割
        parts = [text]
        for sep in separators:
            if sep in text:
                parts = [p.strip() for p in text.split(sep) if p.strip()]
                break

        # 对每个部分，如果包含空格且没有其他分隔符，继续按空格分割
        result = []
        for part in parts:
            if any(sep in part for sep in separators):
                result.append(part)
            elif ' ' in part:
                # 按空格分割成多个字段
                sub_fields = [f.strip() for f in part.split(' ') if f.strip()]
                result.extend(sub_fields)
            else:
                result.append(part)

        # 过滤空字段
        return [f for f in result if f]

    def _build_extract_prompt(self, user_fields: list, analysis_fields: list, doc_type: str) -> str:
        """
        构建提取提示词

        核心原则：用户需求为主，分析结果为辅

        Args:
            user_fields: 用户输入的字段列表（优先使用）
            analysis_fields: 分析得到的字段列表（辅助匹配）
            doc_type: 文档类型

        Returns:
            生成的提示词
        """
        # 确定主要字段：用户需求 > 分析结果
        if user_fields:
            primary_fields = user_fields
            self.log.emit(f"【优先使用用户需求字段】: {primary_fields}")
        elif analysis_fields:
            primary_fields = analysis_fields
            self.log.emit(f"【使用分析结果字段】: {primary_fields}")
        else:
            primary_fields = ["关键信息1", "关键信息2", "关键信息3"]
            self.log.emit("【无可用字段，使用默认】")

        # 构建字段字符串
        fields_str = "\n".join([f"- {f}" for f in primary_fields])

        # 生成提示词
        prompt = f"""请仔细识别这张{doc_type}，提取以下指定字段的信息。

【必须提取的字段】：
{fields_str}

【重要要求】：
1. 严格按照上述字段提取，不要添加或遗漏字段
2. 金额类字段只返回数字，不要包含"元"、"¥"等任何单位符号
3. 如果某个字段在文档中找不到对应值，返回"未找到"
4. 只返回JSON格式，不要其他文字

【返回格式】：
直接返回JSON对象，key为字段名，value为提取的值。"""

        return prompt

    def _match_user_to_real_fields(self, user_requirement: str, real_fields: list, doc_type: str) -> list:
        """
        智能匹配：将用户口语化需求匹配到文档实际字段名

        Args:
            user_requirement: 用户输入的口语化描述（如"日期，付款方，总金额"）
            real_fields: 文档实际字段列表
            doc_type: 文档类型

        Returns:
            匹配后的实际字段名列表
        """
        if not user_requirement:
            return real_fields[:5] if real_fields else []

        if not real_fields:
            return [user_requirement]

        # 构建匹配提示词
        real_fields_str = "、".join(real_fields)

        match_prompt = f"""你是字段匹配专家。用户想要从这份{doc_type}中提取信息，但用户使用的是口语化、自然语言的描述。

【用户的口语化描述】：{user_requirement}
【文档实际可用字段】：{real_fields_str}

请仔细分析用户的描述，理解其真实意图，然后匹配到最合适的实际字段。

匹配示例：
- "付款方" → "付款单位" 或 "付款方名称"
- "收款方" → "收款单位" 或 "收款方名称"
- "总金额"、"金额" → "合计金额" 或 "审批金额" 或 "结算金额"
- "日期" → "日期" 或 "开票日期" 等包含日期的字段

注意：
1. 一个用户需求可能对应多个实际字段
2. 如果用户描述模糊，优先匹配最常见的字段
3. 如果确实无法匹配，返回用户描述中明确提到的关键词

输出格式（只返回JSON）：
{{
    "matched_fields": ["字段1", "字段2", ...]
}}

只返回JSON，不要其他文字。"""

        try:
            matched = self._ai_match_fields(user_requirement, real_fields, doc_type, match_prompt)
            return matched
        except Exception as e:
            self.log.emit(f"匹配过程出错: {e}，使用规则匹配")
            return self._rule_based_match(user_requirement, real_fields)

    def _ai_match_fields(self, user_requirement: str, real_fields: list, doc_type: str, prompt: str) -> list:
        """
        调用AI进行字段匹配（基于字符串描述）
        """
        # 构建简化的匹配请求
        # 由于API需要图片，我们构造一个最小的有效PNG（11x11灰色）
        import base64
        # 11x11 灰色 PNG (满足最小尺寸要求)
        tiny_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPj/HwADBwIABuQYVHgAAAABJRU5ErkJggg=="
        )

        try:
            # 临时创建一个APIClient用于文本分析
            from core import APIClient
            config_mgr = ConfigManager()
            config = config_mgr.load_config()
            api_key = config.get("api", {}).get("key", "")
            base_url = config.get("api", {}).get("base_url", "https://coding.dashscope.aliyuncs.com/v1")
            model = config.get("api", {}).get("model", "qwen3.5-plus")

            temp_api = APIClient(api_key, base_url, model)
            result = temp_api.extract_single_image(tiny_png, prompt, "image/png")

            # 解析匹配结果 - 新格式是 {"matched_fields": [...]}
            matched_fields = result.get("matched_fields", [])
            if matched_fields:
                # 过滤，只保留在 real_fields 中存在的字段
                valid_fields = [f for f in matched_fields if f in real_fields]
                if valid_fields:
                    self.log.emit(f"AI匹配完成: {valid_fields}")
                    return valid_fields

            # 如果AI返回的格式不对，尝试旧格式
            match_list = result.get("匹配结果", [])
            if match_list:
                valid_fields = []
                for m in match_list:
                    mf = m.get("匹配字段", "")
                    if mf in real_fields:
                        valid_fields.append(mf)
                if valid_fields:
                    self.log.emit(f"AI匹配完成: {valid_fields}")
                    return valid_fields

        except Exception as e:
            self.log.emit(f"AI匹配调用失败: {e}")

        # 降级：使用简单规则匹配
        return self._rule_based_match(user_requirement, real_fields)

    def _rule_based_match(self, user_requirement: str, real_fields: list) -> list:
        """
        基于规则的字段匹配（降级方案）

        从用户口语化描述中提取关键词，然后匹配到实际字段
        """
        matched = []
        user_lower = user_requirement.lower()

        # 关键词到字段的映射规则
        keyword_rules = {
            '日期': ['日期', '开票日期', '结算日期'],
            '付款方': ['付款单位', '付款方', '付款方名称'],
            '收款方': ['收款单位', '收款方', '收款方名称'],
            '金额': ['合计金额', '审批金额', '结算金额', '工作费用', '价税合计'],
            '总额': ['合计金额', '审批金额', '结算金额'],
            '总金额': ['合计金额', '审批金额', '结算金额'],
        }

        # 根据关键词匹配
        for keyword, candidates in keyword_rules.items():
            if keyword in user_lower:
                for candidate in candidates:
                    if candidate in real_fields and candidate not in matched:
                        matched.append(candidate)
                        break

        # 如果没匹配到任何字段，但用户提到了日期/金额等，默认添加
        if not matched:
            for rf in real_fields:
                rf_lower = rf.lower()
                if '日期' in rf_lower and '日期' not in matched:
                    matched.append(rf)
                    break

        # 去重并保持顺序
        seen = set()
        unique_matches = []
        for m in matched:
            if m not in seen:
                seen.add(m)
                unique_matches.append(m)

        self.log.emit(f"规则匹配结果: {unique_matches}")
        return unique_matches if unique_matches else list(real_fields[:3])

    def _build_extract_prompt_v2(self, real_fields: list, doc_type: str) -> str:
        """
        构建提取提示词（使用实际字段名）

        Args:
            real_fields: 文档实际字段列表（经过匹配后的）
            doc_type: 文档类型

        Returns:
            生成的提取提示词
        """
        # 构建字段字符串
        fields_str = "\n".join([f"- {f}" for f in real_fields])

        prompt = f"""请仔细识别这张{doc_type}，提取以下指定字段的信息。

【必须提取的字段】：
{fields_str}

【重要要求】：
1. 严格按照上述字段提取，不要添加或遗漏字段
2. 金额类字段只返回数字，不要包含"元"、"¥"等任何单位符号
3. 如果某个字段在文档中找不到对应值，返回"未找到"
4. 只返回JSON格式，不要其他文字

【返回格式】：
直接返回JSON对象，key为字段名，value为提取的值。"""

        return prompt

    def _process_files(self, files, api_client, aggregator, prompt, first_file=None, first_api_client=None, file_proc=None):
        """处理文件列表"""
        total = len(files) + (1 if first_file else 0)
        file_num = 1  # 当前文件的序号

        # 处理第一张（如果需要）
        if first_file:
            self._process_single_file(first_file, api_client, aggregator, prompt, file_num, total, file_proc)
            file_num += 1

        # 处理剩余文件
        for idx, file_item in enumerate(files):
            current = file_num + idx
            self._process_single_file(file_item, api_client, aggregator, prompt, current, total, file_proc)

    def _process_single_file(self, file_item, api_client, aggregator, prompt, current, total, file_proc=None):
        """处理单个文件"""
        self.progress.emit(current, total, f"正在处理: {file_item.original_path.name}")
        self.log.emit(f"[{current}/{total}] {file_item.original_path.name}")

        try:
            if file_item.file_type == "pdf":
                self.log.emit("  PDF转图片...")
                image_data_list = file_proc.convert_pdf_to_images(file_item.original_path)
                self.log.emit(f"  共 {len(image_data_list)} 页")

                page_results = []
                for i, img_data in enumerate(image_data_list):
                    self.log.emit(f"  识别第 {i+1} 页...")
                    result = api_client.extract_single_image(img_data, prompt)
                    page_results.append(result)

                aggregator.merge_pdf_results(file_item.original_path.name, page_results)
                self.log.emit("  多页已合并为1条记录")

            else:
                with open(file_item.original_path, 'rb') as f:
                    img_data = f.read()

                ext = file_item.original_path.suffix.lower()
                mime_type = "image/jpeg" if ext in [".jpg", ".jpeg"] else "image/png"
                result = api_client.extract_single_image(img_data, prompt, mime_type)
                aggregator.add_result(file_item.original_path.name, result, "图片")

            self.log.emit("  完成")

        except Exception as e:
            self.log.emit(f"  错误: {str(e)}")
            aggregator.add_result(file_item.original_path.name, {"错误": str(e)}, file_item.file_type)

        if file_proc:
            file_proc.cleanup_file(file_item)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config_mgr = ConfigManager()
        self.worker = None
        self.init_ui()
        self.load_config()

    def init_ui(self):
        self.setWindowTitle("文档内容提取器")
        self.setMinimumSize(850, 950)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout()
        layout.setSpacing(12)
        layout.setContentsMargins(20, 15, 20, 15)
        central_widget.setLayout(layout)

        # ===== 标题 =====
        title_label = QLabel("文档内容提取器")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        # ===== 第一行：文件夹选择 =====
        folder_group = QGroupBox("待处理文件夹")
        folder_layout = QHBoxLayout()

        self.folder_input = QLineEdit()
        self.folder_input.setPlaceholderText("选择包含PDF或图片文件的文件夹...")
        folder_layout.addWidget(self.folder_input)

        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self.browse_folder)
        folder_layout.addWidget(self.browse_btn)

        folder_group.setLayout(folder_layout)
        layout.addWidget(folder_group)

        # ===== 第二行：API配置 + 文档类型 并排 =====
        row2_layout = QHBoxLayout()
        row2_layout.setSpacing(15)

        # API配置
        api_group = QGroupBox("API配置")
        api_layout = QVBoxLayout()
        api_layout.setContentsMargins(10, 8, 10, 8)

        self.api_key_input = QLineEdit()
        self.api_key_input.setPlaceholderText("输入API Key...")
        self.api_key_input.setEchoMode(QLineEdit.Password)
        api_layout.addWidget(self.api_key_input)

        api_group.setLayout(api_layout)
        row2_layout.addWidget(api_group, 3)

        # 文档类型 - 单选按钮
        type_group = QGroupBox("文档类型")
        type_layout = QVBoxLayout()
        type_layout.setContentsMargins(10, 8, 10, 8)

        # 创建按钮组
        self.type_btn_group = QButtonGroup()

        self.radio_invoice = QRadioButton("发票（内置提示词）")
        self.radio_other = QRadioButton("其他（自定义提取）")

        # 两个按钮都连接信号
        self.radio_invoice.toggled.connect(self.on_doc_type_toggled)
        self.radio_other.toggled.connect(self.on_doc_type_toggled)

        self.type_btn_group.addButton(self.radio_invoice, 0)
        self.type_btn_group.addButton(self.radio_other, 1)

        # 默认选中发票
        self.radio_invoice.setChecked(True)

        type_layout.addWidget(self.radio_invoice)
        type_layout.addWidget(self.radio_other)

        type_group.setLayout(type_layout)
        row2_layout.addWidget(type_group, 1)

        layout.addLayout(row2_layout)

        # ===== 用户需求输入（选择"其他"时显示）=====
        self.requirement_group = QGroupBox("提取要求")
        self.requirement_group.setVisible(False)
        req_layout = QVBoxLayout()

        req_label = QLabel("描述你要从文档中提取的信息（如：甲方乙方、金额、日期、合同编号等）")
        req_label.setStyleSheet("color: #666;")
        req_layout.addWidget(req_label)

        self.requirement_input = QTextEdit()
        self.requirement_input.setPlaceholderText("例如：提取合同中的甲方名称、乙方名称、合同金额、签订日期、合同有效期...")
        self.requirement_input.setMinimumHeight(200)
        req_layout.addWidget(self.requirement_input)

        self.requirement_group.setLayout(req_layout)
        layout.addWidget(self.requirement_group)

        # ===== 开始按钮 =====
        self.start_btn = QPushButton("开始处理")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.clicked.connect(self.start_processing)
        layout.addWidget(self.start_btn)

        # ===== 进度显示 =====
        progress_layout = QHBoxLayout()

        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_bar)

        self.progress_label = QLabel("0%")
        self.progress_label.setMinimumWidth(55)
        progress_layout.addWidget(self.progress_label)

        layout.addLayout(progress_layout)

        # ===== 处理日志 =====
        log_group = QGroupBox("处理日志")
        log_layout = QVBoxLayout()

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(400)  # 增加日志高度
        log_layout.addWidget(self.log_text)

        log_group.setLayout(log_layout)
        layout.addWidget(log_group)

        layout.addStretch()

    def load_config(self):
        """加载配置"""
        try:
            config = self.config_mgr.load_config()

            # 加载上次使用的配置
            last_used = config.get("last_used", {})
            if last_used.get("folder"):
                self.folder_input.setText(last_used["folder"])
            if last_used.get("doc_type"):
                if last_used["doc_type"] == "invoice":
                    self.radio_invoice.setChecked(True)
                else:
                    self.radio_other.setChecked(True)
                self.on_doc_type_toggled(True)
            if last_used.get("custom_prompt"):
                self.requirement_input.setText(last_used["custom_prompt"])

            # 加载API Key
            api_key = config.get("api", {}).get("key", "")
            if api_key:
                self.api_key_input.setText(api_key)

        except Exception as e:
            self.log(f"加载配置失败: {e}")

    def save_config(self):
        """保存配置"""
        try:
            self.config_mgr.api_key = self.api_key_input.text()
            doc_type = "invoice" if self.radio_invoice.isChecked() else "other"
            self.config_mgr.save_last_used(
                folder=self.folder_input.text(),
                doc_type=doc_type,
                custom_prompt=self.requirement_input.toPlainText()
            )
        except Exception as e:
            self.log(f"保存配置失败: {e}")

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "选择文件夹", str(Path.home())
        )
        if folder:
            self.folder_input.setText(folder)

    def on_doc_type_toggled(self, checked):
        """单选按钮切换"""
        if checked:
            # 懒加载检查UI组件是否存在（可能在load_config时信号触发）
            if hasattr(self, 'requirement_group'):
                self.requirement_group.setVisible(self.radio_other.isChecked())
            if hasattr(self, 'start_btn'):
                if self.radio_invoice.isChecked():
                    self.start_btn.setText("开始处理（发票）")
                else:
                    self.start_btn.setText("开始处理（分析+提取）")

    def start_processing(self):
        # 验证输入
        folder = self.folder_input.text().strip()
        if not folder:
            QMessageBox.warning(self, "提示", "请选择待处理文件夹")
            return

        if not Path(folder).exists():
            QMessageBox.warning(self, "提示", "文件夹不存在")
            return

        api_key = self.api_key_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "提示", "请输入API Key")
            return

        doc_type = "invoice" if self.radio_invoice.isChecked() else "other"
        user_requirement = self.requirement_input.toPlainText().strip()

        # 保存配置
        self.save_config()

        # 禁用按钮
        self.start_btn.setEnabled(False)
        self.browse_btn.setEnabled(False)

        # 加载配置
        config = self.config_mgr.load_config()
        base_url = config.get("api", {}).get("base_url", "https://coding.dashscope.aliyuncs.com/v1")
        model = config.get("api", {}).get("model", "qwen3.5-plus")

        # 清空日志
        self.log_text.clear()
        self.log(f"文档类型: {'发票' if doc_type == 'invoice' else '其他'}")
        if doc_type == "other" and user_requirement:
            self.log(f"用户需求: {user_requirement[:50]}..." if len(user_requirement) > 50 else f"用户需求: {user_requirement}")

        # 启动工作线程
        self.worker = Worker(folder, api_key, base_url, model, doc_type, user_requirement)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.worker.log.connect(self.append_log)
        self.worker.start()

    def on_progress(self, current, total, message):
        percent = int(current * 100 / total) if total > 0 else 0
        self.progress_bar.setValue(percent)
        self.progress_label.setText(f"{percent}% ({current}/{total})")
        self.log_text.append(f"<b>{message}</b>")

    def on_finished(self, success, message):
        self.start_btn.setEnabled(True)
        self.browse_btn.setEnabled(True)

        if success:
            QMessageBox.information(self, "完成", message)
        else:
            QMessageBox.critical(self, "错误", message)

    def append_log(self, message):
        self.log_text.append(message)

    def log(self, message):
        self.log_text.append(message)


def main():
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
