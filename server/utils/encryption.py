"""
小黄 · 加密工具

用于对话备份的加密/解密。
使用 Fernet (AES-128-CBC) 对称加密。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("xiaohuang.encryption")


def _get_or_create_key(key_path: Path) -> bytes:
    """获取或生成加密密钥"""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        logger.warning("cryptography 库未安装，跳过加密")
        return b""

    if key_path.exists():
        return key_path.read_bytes()

    key = Fernet.generate_key()
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(key)
    logger.info("已生成新的加密密钥: %s", key_path)
    return key


def encrypt_data(data: Any, key_path: Path) -> bytes:
    """加密任意可 JSON 序列化的数据"""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        # 降级：不加密，直接返回 JSON bytes
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    key = _get_or_create_key(key_path)
    f = Fernet(key)
    plaintext = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return f.encrypt(plaintext)


def decrypt_data(encrypted: bytes, key_path: Path) -> Any:
    """解密数据"""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return json.loads(encrypted.decode("utf-8"))

    key = _get_or_create_key(key_path)
    f = Fernet(key)
    plaintext = f.decrypt(encrypted)
    return json.loads(plaintext.decode("utf-8"))


def save_encrypted(data: Any, filepath: Path, key_path: Path):
    """加密后保存到文件"""
    encrypted = encrypt_data(data, key_path)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    filepath.write_bytes(encrypted)


def load_encrypted(filepath: Path, key_path: Path) -> Any:
    """从加密文件加载"""
    if not filepath.exists():
        return None
    encrypted = filepath.read_bytes()
    return decrypt_data(encrypted, key_path)
