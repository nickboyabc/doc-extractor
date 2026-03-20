import base64
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from openai import OpenAI

class APIClient:
    """多模态API调用客户端"""

    def __init__(self, api_key: str, base_url: str, model: str):
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def _encode_image(self, image_data: bytes) -> str:
        """将图片数据编码为base64"""
        return base64.b64encode(image_data).decode("utf-8")

    def _call_api(self, image_data: bytes, prompt: str, mime_type: str = "image/png") -> Dict[str, Any]:
        """调用API提取信息"""
        img_base64 = self._encode_image(image_data)

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{img_base64}"}
                    },
                    {
                        "type": "text",
                        "text": prompt
                    }
                ]
            }]
        )

        result_text = response.choices[0].message.content
        return self._parse_result(result_text)

    def _parse_result(self, result_text: str) -> Dict[str, Any]:
        """解析API返回结果"""
        # 清理可能的markdown格式
        result_text = result_text.replace('```json', '').replace('```', '').strip()

        # 尝试解析为JSON
        try:
            return json.loads(result_text)
        except json.JSONDecodeError:
            pass

        # 尝试从非JSON文本中提取键值对
        extracted = self._extract_key_values(result_text)
        if extracted:
            return extracted

        # 如果都失败，返回原始文本
        return {"识别结果": result_text}

    def _extract_key_values(self, text: str) -> Dict[str, Any]:
        """从非结构化文本中提取键值对"""
        import re
        result = {}

        # 匹配 "字段名: 值" 或 "字段名：值" 格式
        # 匹配 **字段名:** 或 - 字段名: 格式
        patterns = [
            r'\*\*([^*：:]+)\*\*[：:]\s*([^\n]+)',  # **字段名:** 值
            r'[*-]\s*([^*：:：]+)[：:：]\s*([^\n]+)',  # - 字段名: 值
            r'^([^\s：:：]+)[：:：]\s*([^\n]+)',  # 字段名: 值 (行首)
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text, re.MULTILINE)
            for key, value in matches:
                key = key.strip()
                value = value.strip().strip('*').strip()
                if key and value and len(key) < 20 and len(value) < 200:
                    result[key] = value

        return result if result else {}

    def extract_from_images(self, image_data_list: List[bytes], prompt: str) -> Dict[str, Any]:
        """
        从多张图片提取信息并合并结果
        用于处理多页PDF
        """
        all_results = []

        for img_data in image_data_list:
            result = self._call_api(img_data, prompt, "image/png")
            all_results.append(result)

        # 合并多页结果
        return self._merge_results(all_results)

    def _merge_results(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        合并多个结果
        对于相同字段，优先取非空值
        """
        if not results:
            return {}

        if len(results) == 1:
            return results[0]

        merged = {}
        all_keys = set()
        for r in results:
            all_keys.update(r.keys())

        for key in all_keys:
            values = [r.get(key, "") for r in results if r.get(key)]
            # 取第一个非空值
            merged[key] = values[0] if values else "未找到"

        return merged

    def extract_single_image(self, image_data: bytes, prompt: str, mime_type: str = "image/png") -> Dict[str, Any]:
        """从单张图片提取信息"""
        return self._call_api(image_data, prompt, mime_type)
