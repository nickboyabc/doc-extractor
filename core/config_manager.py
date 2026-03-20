"""
配置管理模块
管理应用程序配置，读取和保存config.json
"""

import json
from pathlib import Path
from typing import Optional


class ConfigManager:
    """配置管理器"""

    def __init__(self, config_path: Optional[Path] = None):
        if config_path is None:
            self.config_path = Path(__file__).parent.parent / "config.json"
        else:
            self.config_path = Path(config_path)
        self._ensure_config_exists()

    def _ensure_config_exists(self):
        """确保配置文件存在"""
        if not self.config_path.exists():
            default_config = {
                "api": {
                    "key": "",
                    "base_url": "https://coding.dashscope.aliyuncs.com/v1",
                    "model": "qwen3.5-plus"
                },
                "last_used": {
                    "folder": "",
                    "doc_type": "invoice",
                    "custom_prompt": ""
                }
            }
            self.save_config(default_config)

    def load_config(self) -> dict:
        """加载配置"""
        with open(self.config_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def save_config(self, config: dict):
        """保存配置"""
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    @property
    def api_key(self) -> str:
        return self.load_config()["api"]["key"]

    @api_key.setter
    def api_key(self, value: str):
        config = self.load_config()
        config["api"]["key"] = value
        self.save_config(config)

    @property
    def base_url(self) -> str:
        return self.load_config()["api"]["base_url"]

    @property
    def model(self) -> str:
        return self.load_config()["api"]["model"]

    def is_api_configured(self) -> bool:
        """检查API是否已配置"""
        key = self.api_key
        return bool(key and key.strip())

    def get_last_used(self) -> dict:
        """获取上次使用的配置"""
        return self.load_config().get("last_used", {})

    def save_last_used(self, folder: str = "", doc_type: str = "invoice", custom_prompt: str = ""):
        """保存上次使用的配置"""
        config = self.load_config()
        config["last_used"] = {
            "folder": folder,
            "doc_type": doc_type,
            "custom_prompt": custom_prompt
        }
        self.save_config(config)
