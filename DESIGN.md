# 文档内容提取器 - 项目设计文档

## 一、项目概述

### 1.1 项目简介
文档内容提取器是一款基于 PyQt5 的桌面应用程序，通过调用阿里云 DashScope 多模态 AI API，实现从 PDF 和图片文件中批量提取指定字段信息，并导出到 Excel。

### 1.2 核心功能
- 支持 PDF 和图片（JPG/PNG）批量处理
- 内置发票识别提示词 + 自定义字段提取
- **两步智能提取**：先分析文档结构，再批量提取
- **语义字段匹配**：用户口语化需求自动匹配到文档实际字段
- 多页 PDF 合为一条记录
- 自动清理临时文件
- 配置持久化（API Key、上次配置）

### 1.3 技术栈
| 组件 | 技术 |
|------|------|
| GUI 框架 | PyQt5 |
| API 调用 | OpenAI 兼容接口（DashScope）|
| PDF 处理 | PyMuPDF (fitz) |
| 数据导出 | pandas + openpyxl |
| 配置存储 | JSON |

---

## 二、项目结构

```
文档提取工具/
├── main.py                      # 应用入口
├── config.json                  # 配置文件（API Key、用户偏好）
├── core/
│   ├── __init__.py
│   ├── config_manager.py        # 配置管理（读写 config.json）
│   ├── file_processor.py        # 文件扫描、PDF转图片、临时文件清理
│   ├── api_client.py            # 多模态 API 调用封装
│   └── result_aggregator.py     # 结果汇总、PDF多页合并、Excel导出
├── presets/
│   └── __init__.py              # 内置提示词（发票、分析）
├── ui/
│   ├── __init__.py
│   └── main_window.py           # 主窗口（Worker 线程处理后台任务）
└── __temp__/                    # PDF 转图片的临时目录
```

---

## 三、核心流程

### 3.1 整体数据流

```mermaid
flowchart TD
    A[用户选择文件夹] --> B[扫描文件]
    B --> C{PDF or 图片?}
    C -->|PDF| D[转换为多张图片]
    C -->|图片| E[直接读取字节]
    D --> F[调用 AI API 提取]
    E --> F
    F --> G[合并到结果列表]
    G --> H{还有文件?}
    H -->|是| F
    H -->|否| I[导出 Excel]
```

### 3.2 两步提取流程（"其他"类型）

```mermaid
flowchart TD
    A[用户输入口语化需求] --> B[扫描文件夹]
    B --> C[分析第一张图片结构]
    C --> D[获取文档实际字段列表]
    D --> E{用户需求 + 实际字段}
    E --> F[AI 语义匹配]
    F --> G{匹配成功?}
    G -->|是| H[生成提取提示词]
    G -->|否| I[规则降级匹配]
    I --> H
    H --> J[批量提取剩余文件]
    J --> K[合并结果]
    K --> L[导出 Excel]
```

**关键设计原则**：用户需求是 PRIMARY，AI 分析结果是 SUPPLEMENT。匹配结果使用文档真实字段名。

---

## 四、模块详解

### 4.1 ConfigManager（配置管理）

**职责**：管理 `config.json` 的读写

**配置结构**：
```json
{
  "api": {
    "key": "sk-sp-xxx",
    "base_url": "https://coding.dashscope.aliyuncs.com/v1",
    "model": "qwen3.5-plus"
  },
  "last_used": {
    "folder": "C:/Users/xxx/文档",
    "doc_type": "other",
    "custom_prompt": "提取 日期，付款方 总金额"
  }
}
```

**关键方法**：
| 方法 | 说明 |
|------|------|
| `load_config()` | 读取完整配置 |
| `save_config(config)` | 保存完整配置 |
| `save_last_used(folder, doc_type, custom_prompt)` | 保存用户偏好 |
| `is_api_configured()` | 检查 API Key 是否配置 |

---

### 4.2 FileProcessor（文件处理）

**职责**：
1. 扫描目录下的 PDF 和图片文件
2. PDF 转图片（用于 OCR 识别）
3. 清理临时文件

**关键类**：
```python
@dataclass
class FileItem:
    original_path: Path      # 原始文件路径
    file_type: str          # "pdf" or "image"
    temp_images: List[Path] # 临时图片列表
    file_id: str            # 唯一标识
```

**关键方法**：
| 方法 | 说明 |
|------|------|
| `scan_directory(directory)` | 递归扫描，返回 `FileItem` 列表 |
| `convert_pdf_to_images(pdf_path)` | PDF 转 PNG 字节列表 |
| `cleanup_file(file_item)` | 清理单个文件的临时图片 |
| `cleanup_all()` | 清理所有临时文件 |

**PDF 转图片参数**：150 DPI，PNG 格式

---

### 4.3 APIClient（API 调用）

**职责**：封装 OpenAI 兼容接口的多模态调用

**关键方法**：
| 方法 | 说明 |
|------|------|
| `extract_single_image(image_data, prompt, mime_type)` | 从单张图片提取 |
| `extract_from_images(image_data_list, prompt)` | 从多张图片提取并合并 |
| `_parse_result(result_text)` | 解析 API 返回（JSON 优先）|

**MIME 类型映射**：
- `.jpg` / `.jpeg` → `image/jpeg`
- 其他 → `image/png`

**结果解析策略**：
1. 尝试直接解析为 JSON
2. 失败则用正则提取 `key: value` 键值对
3. 完全失败返回 `{"识别结果": raw_text}`

---

### 4.4 ResultAggregator（结果汇总）

**职责**：
1. 收集每条文件的提取结果
2. 合并多页 PDF 为一条记录
3. 导出到 Excel

**关键方法**：
| 方法 | 说明 |
|------|------|
| `add_result(source_file, data, file_type)` | 添加一条记录 |
| `merge_pdf_results(source_file, page_results)` | 合并多页 PDF |
| `export_to_excel(output_dir)` | 导出 Excel |

**Excel 列顺序**：源文件、文件类型、处理时间（前3列固定），其余字段按发现顺序排列

**PDF 多页合并策略**：相同 key 取第一个非空值

---

### 4.5 MainWindow + Worker（UI 与后台处理）

**MainWindow**：
- 初始化 PyQt5 界面
- 管理配置加载/保存
- 响应用户操作（选择文件夹、开始处理）
- 显示进度和日志

**Worker**（后台线程）：
- 继承 `QThread`
- 通过信号与主线程通信：
  - `progress(current, total, message)` - 进度更新
  - `finished(success, message)` - 处理完成
  - `log(message)` - 日志消息

**两步处理核心逻辑**（`_process_with_analysis`）：
1. **第一步**：分析第一张图片
   - 调用 `ANALYZE_PROMPT` 获取文档结构
   - 提取 `字段列表` 和 `文档类型`
2. **第二步**：语义匹配 + 批量提取
   - 将用户口语化需求 + 实际字段 发送给 AI
   - AI 返回匹配的实际字段名
   - 使用匹配结果生成提取提示词
   - 批量处理剩余文件

---

## 五、提示词设计

### 5.1 内置提示词

**ANALYZE_PROMPT**（分析文档结构）：
```
请分析这张图片中的文档结构：
1. 这是什么类型的文档？
2. 找出所有可能的字段/信息项
3. 以JSON格式返回：
{"文档类型": "xxx", "字段列表": ["字段1", "字段2", ...]}

只返回JSON。
```

**INVOICE_PROMPT**（发票识别）：
```
请仔细识别这张中国增值税发票，提取以下关键信息。

重要：金额类字段只返回数字，不要包含"元"、"¥"等任何单位符号！

[字段列表...]

如果某个字段找不到，返回"未找到"。只返回JSON，不要其他文字。
```

### 5.2 字段匹配提示词（动态生成）

```python
match_prompt = f"""你是字段匹配专家。用户想要从这份{doc_type}中提取信息，
但用户使用的是口语化、自然语言的描述。

【用户的口语化描述】：{user_requirement}
【文档实际可用字段】：{real_fields_str}

请仔细分析用户的描述，理解其真实意图，然后匹配到最合适的实际字段。

匹配示例：
- "付款方" → "付款单位"
- "总金额" → "合计金额"

输出格式（只返回JSON）：
{{"matched_fields": ["字段1", "字段2", ...]}}
"""
```

### 5.3 提取提示词（基于匹配结果）

```python
prompt = f"""请仔细识别这张{doc_type}，提取以下指定字段的信息。

【必须提取的字段】：
- 日期
- 付款单位
- 合计金额

【重要要求】：
1. 严格按照上述字段提取，不要添加或遗漏字段
2. 金额类字段只返回数字，不要包含"元"、"¥"等任何单位符号
3. 如果某个字段在文档中找不到对应值，返回"未找到"
4. 只返回JSON格式，不要其他文字
"""
```

---

## 六、字段匹配算法

### 6.1 AI 语义匹配（主方案）

```
用户需求 + 实际字段列表 → AI 理解 → 匹配字段名
```

AI 理解"付款方 总金额"后，会匹配到"付款单位"、"合计金额"等实际字段。

### 6.2 规则匹配（降级方案）

当 AI 调用失败时，使用关键词规则：

| 用户关键词 | 匹配候选 |
|-----------|---------|
| 日期 | 日期、开票日期、结算日期 |
| 付款方 | 付款单位、付款方名称 |
| 收款方 | 收款单位、收款方名称 |
| 金额/总额/总金额 | 合计金额、审批金额、结算金额、工作费用 |

### 6.3 匹配优先级

```
AI 语义匹配 → 规则匹配 → 默认使用分析结果前3个字段
```

---

## 七、关键数据流

### 7.1 单文件处理流程

```mermaid
sequenceDiagram
    participant User as 用户
    participant UI as MainWindow
    participant Worker as Worker线程
    participant FP as FileProcessor
    participant API as APIClient
    participant RA as ResultAggregator

    User->>UI: 选择文件夹、输入需求
    User->>UI: 点击"开始处理"
    UI->>Worker: 启动后台线程
    Worker->>FP: scan_directory()
    Worker->>FP: convert_pdf_to_images() 或 读取图片字节
    Worker->>API: extract_single_image()
    API-->>Worker: {字段: 值, ...}
    Worker->>RA: add_result() 或 merge_pdf_results()
    Worker->>FP: cleanup_file()
    Worker->>UI: progress信号
    UI-->>User: 更新进度条
    Worker->>RA: export_to_excel()
    Worker->>UI: finished信号
```

### 7.2 两步提取时序

```mermaid
sequenceDiagram
    participant W as Worker
    participant API as APIClient

    W->>API: 分析第一张图片 (ANALYZE_PROMPT)
    API-->>W: {文档类型: "资金结算审批表", 字段列表: [...]}

    W->>W: 解析用户需求文本

    W->>API: 语义匹配 (用户需求 + 实际字段)
    API-->>W: {matched_fields: ["日期", "付款单位", "合计金额"]}

    W->>W: 生成提取提示词

    loop 剩余文件
        W->>API: extract_single_image(图片, 提取提示词)
        API-->>W: {日期: "2025年9月9日", 付款单位: "...", 合计金额: "159000"}
    end
```

---

## 八、异常处理

### 8.1 各模块异常处理

| 模块 | 异常处理策略 |
|------|-------------|
| FileProcessor | 文件不存在/无法读取 → 记录日志，跳过该文件 |
| APIClient | API 调用失败 → 返回 `{"错误": str(e)}` |
| ResultAggregator | 无结果时 → `export_to_excel` 返回 None |
| Worker | 任何异常 → `finished.emit(False, str(e))` |

### 8.2 API 响应解析失败

当 API 返回非 JSON 时：
1. 尝试正则提取 `key: value` 键值对
2. 正则失败 → 返回 `{"识别结果": raw_text}`

---

## 九、配置持久化

### 9.1 启动时加载配置
```python
def load_config(self):
    config = self.config_mgr.load_config()
    last_used = config.get("last_used", {})
    self.folder_input.setText(last_used.get("folder", ""))
    # 设置文档类型单选按钮
    # 填充自定义提示词
```

### 9.2 处理前保存配置
```python
def start_processing(self):
    self.save_config()  # 保存用户输入的配置
```

### 9.3 配置字段

| 字段 | 类型 | 说明 |
|------|------|------|
| api.key | string | API Key（必填）|
| api.base_url | string | API 地址 |
| api.model | string | 模型名称 |
| last_used.folder | string | 上次处理文件夹 |
| last_used.doc_type | string | "invoice" 或 "other" |
| last_used.custom_prompt | string | 上次自定义提示词 |

---

## 十、文件命名规范

| 类型 | 规范 |
|------|------|
| 源文件 | 保持原文件名 |
| 提取结果 | `提取结果_YYYYMMDD_HHmmss.xlsx` |
| 临时目录 | `__temp__/` |

---

## 十一、升级维护指南

### 11.1 添加新文档类型

1. 在 `presets/__init__.py` 添加新提示词常量
2. 在 `MainWindow.init_ui()` 添加新的单选按钮或下拉选项
3. 在 `Worker._process()` 添加类型分支

### 11.2 修改字段匹配逻辑

匹配逻辑位于以下方法：
- `_match_user_to_real_fields()` - AI 语义匹配入口
- `_ai_match_fields()` - AI 调用
- `_rule_based_match()` - 规则降级

### 11.3 扩展 API 提供商

当前 `APIClient` 使用 OpenAI 兼容接口。如需更换：
1. 修改 `core/api_client.py` 中的 `_call_api()` 方法
2. 或创建新的 `APIClient` 子类

### 11.4 UI 调整

- 窗口大小：`setMinimumSize(850, 950)`
- 日志区域高度：400px
- 需求输入区域高度：200px

---

## 十二、已知限制

1. **API Key 暴露**：当前保存在 `config.json` 明文中，建议后续加密存储
2. **无重试机制**：API 调用失败直接跳过，无自动重试
3. **PDF 识别依赖**：扫描版 PDF 需要通过图片 OCR 识别
4. **单线程处理**：文件串行处理，大批量文件较慢

---

## 十三、版本历史

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| v1.0 | 2026-03-20 | 初始版本，支持发票/自定义两类提取 |
| v1.1 | 2026-03-20 | 两步智能提取，AI 语义字段匹配 |
