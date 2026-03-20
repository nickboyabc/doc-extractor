# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

文档内容提取器 - PyQt5 桌面应用，通过阿里云 DashScope 多模态 AI API 从 PDF/图片批量提取信息并导出 Excel。

## 运行命令

```bash
cd 文档提取工具
pip install -r requirements.txt
python main.py
```

## 架构要点

### 双模式处理

| 模式 | 处理流程 |
|------|----------|
| **发票** | 直接调用内置提示词提取 |
| **其他** | 先分析第一张图片结构 → AI 语义匹配用户需求到实际字段 → 批量提取 |

### 核心设计原则

**用户需求是 PRIMARY，AI 分析结果是 SUPPLEMENT**。字段匹配使用文档真实字段名。

### 关键数据流

```
文件夹扫描 → FileItem列表 → Worker后台线程处理
    ↓
PDF: convert_pdf_to_images() → 多页分别API调用 → merge_pdf_results()
图片: 直接读取字节 → 单次API调用 → add_result()
    ↓
export_to_excel() → 提取结果_YYYYMMDD_HHmmss.xlsx
```

### Worker 线程通信

```python
progress.emit(current, total, message)  # 进度更新
finished.emit(success, message)         # 完成信号
log.emit(message)                       # 日志消息
```

## 模块职责

| 模块 | 职责 |
|------|------|
| `core/config_manager.py` | config.json 读写，API Key/用户偏好持久化 |
| `core/file_processor.py` | 目录扫描、PDF转图片(150DPI)、临时文件清理 |
| `core/api_client.py` | OpenAI兼容接口调用，JSON解析（正则降级） |
| `core/result_aggregator.py` | 结果收集、多页PDF合并、Excel导出 |
| `presets/__init__.py` | 内置提示词（ANALYZE_PROMPT, INVOICE_PROMPT） |
| `ui/main_window.py` | MainWindow + Worker（QThread），两步处理逻辑 |

## 字段匹配降级策略

```
AI语义匹配 → 规则匹配(_rule_based_match) → 默认取分析结果前3字段
```

## 中文路径处理

所有文件路径操作使用 `pathlib`。API 调用时图片数据通过 base64 传递，不经过命令行。

## 提示词位置

- 分析提示词：`presets/__init__.py` → `ANALYZE_PROMPT`
- 发票提示词：`presets/__init__.py` → `INVOICE_PROMPT`
- 字段匹配提示词：`ui/main_window.py` → `_match_user_to_real_fields()` 内动态生成
- 提取提示词：`ui/main_window.py` → `_build_extract_prompt_v2()`

## 已知限制

1. API Key 明文存储在 config.json
2. 无 API 调用重试机制
3. 文件串行处理，无并发
4. 扫描版 PDF 需 OCR 识别
