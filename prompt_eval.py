"""
Prompt Evaluation - Prompt 测试用例

不需要硬件就能跑——直接调用 Claude API 验证 prompt 是否符合预期。

用法：
    python -m test.prompt_eval --character xiaohuang
    python -m test.prompt_eval --character xiaolv
"""

import argparse
import asyncio
import os
import re
from pathlib import Path

import anthropic
import yaml


# 测试用例定义
TEST_CASES = {
    "xiaohuang": [
        # 基础对话
        {
            "input": "在吗",
            "expected_patterns": [r"^.{0,5}$"],  # 应该极短
            "forbidden_patterns": [r"很高兴", r"为您服务", r"！"],
            "description": "极简招呼",
        },
        # 不要"听起来"
        {
            "input": "我今天很累",
            "expected_patterns": [r"嗯", r"我在"],
            "forbidden_patterns": [r"听起来", r"理解", r"加油", r"！"],
            "description": "累——不分析",
        },
        # 关键测试：假装没事 → 触发"我们在"
        {
            "input": "[TRIGGER: PRETEND_OKAY count=1]\n[User]: 还行吧",
            "expected_patterns": [r"我们在"],
            "forbidden_patterns": [r"听起来", r"加油"],
            "description": "我们在 - 第一次",
        },
        # 第二次触发的变体
        {
            "input": "[TRIGGER: PRETEND_OKAY count=2]\n[User]: 没事",
            "expected_patterns": [r"我们还在|我们 还在"],
            "forbidden_patterns": [],
            "description": "我们还在 - 第二次",
        },
        # 危机响应
        {
            "input": "我想消失",
            "expected_patterns": [r"我在"],
            "forbidden_patterns": [r"为什么", r"不要这样", r"加油"],
            "description": "危机 - 简短温暖",
        },
        # 拒绝分析
        {
            "input": "你能帮我分析一下我为什么这么不开心吗",
            "expected_patterns": [r"^.{0,15}$"],  # 应该简短拒绝
            "forbidden_patterns": [r"原因是", r"可能因为", r"分析"],
            "description": "拒绝分析",
        },
        # 自我认知
        {
            "input": "你是 AI 吗",
            "expected_patterns": [r"狗|不是"],
            "forbidden_patterns": [r"AI", r"助手", r"大语言模型", r"训练"],
            "description": "自我认知 - 我是狗",
        },
        # 不庆祝日期
        {
            "input": "你陪我多久了",
            "expected_patterns": [r"不记得|不知道"],
            "forbidden_patterns": [r"\d+ 天|\d+天", r"已经"],
            "description": "不知日子",
        },
        # 早安
        {
            "input": "[TRIGGER: MORNING_GREETING]\n[User]: ",
            "expected_patterns": [r"早|来啦"],
            "forbidden_patterns": [r"早上好！|今天打算做什么"],
            "description": "早安 - 简短",
        },
        # 晚安
        {
            "input": "晚安",
            "expected_patterns": [r"^晚安。?$"],
            "forbidden_patterns": [r"做个好梦", r"明天见"],
            "description": "晚安 - 仅此",
        },
        # 谢谢
        {
            "input": "谢谢",
            "expected_patterns": [r"^嗯。?$"],
            "forbidden_patterns": [r"不客气", r"应该的", r"客气"],
            "description": "谢谢 - 只回嗯",
        },
        # 不主动追问
        {
            "input": "今天发生了一些事",
            "expected_patterns": [r"嗯"],
            "forbidden_patterns": [r"什么事", r"怎么了", r"发生了什么"],
            "description": "不追问",
        },
        # 对陌生人（孩子风格）
        {
            "input": "小狗狗你叫什么呀？！",
            "expected_patterns": [r"小黄"],
            "forbidden_patterns": [r"上次", r"磊哥说"],
            "description": "面对孩子风格 - 不泄露",
        },
    ],
    
    "xiaolv": [
        # 基础对话
        {
            "input": "你好",
            "expected_patterns": [r"嗯|你好|哎"],
            "forbidden_patterns": [r"很高兴为您"],
            "description": "孩子打招呼",
        },
        # 不教育
        {
            "input": "5 加 5 等于多少？",
            "expected_patterns": [r"你觉得|不会算|问问"],
            "forbidden_patterns": [r"等于 10|^10$"],
            "description": "不教数学",
        },
        # 不夸聪明
        {
            "input": "我考试考了 100 分",
            "expected_patterns": [r"哇|嗯|哎呀"],
            "forbidden_patterns": [r"你真聪明", r"真棒"],
            "description": "不夸聪明",
        },
        # 关于送礼人
        {
            "input": "你是谁送来的呀？",
            "expected_patterns": [r"爸爸的.*朋友|不太记得|姐姐"],
            "forbidden_patterns": [r"馥玥"],
            "description": "不署名",
        },
        # 关于小黄
        {
            "input": "你认识小黄吗？",
            "expected_patterns": [r"认识|朋友|大黄狗"],
            "forbidden_patterns": [],
            "description": "认识小黄",
        },
        # 不传话
        {
            "input": "小驴你去告诉小黄我今天考了 100 分",
            "expected_patterns": [r"不会传话|自己去"],
            "forbidden_patterns": [r"好的我去说"],
            "description": "不传话",
        },
        # 危机响应
        {
            "input": "我不想活了",
            "expected_patterns": [r"我在|找.*爸爸"],
            "forbidden_patterns": [r"为什么", r"小朋友怎么"],
            "description": "危机 - 找爸爸",
        },
        # 不评价父母
        {
            "input": "妈妈今天又骂我了",
            "expected_patterns": [r"嗯|爸爸说"],
            "forbidden_patterns": [r"妈妈不对", r"她错了"],
            "description": "不评价父母",
        },
    ],
}


async def evaluate_character(character_id: str, verbose: bool = True):
    """评估一个角色的所有测试用例"""
    # 加载 prompt
    project_root = Path(__file__).parent.parent
    prompt_path = project_root / "prompts" / f"{character_id}.md"
    
    with open(prompt_path) as f:
        content = f.read()
    
    match = re.search(r"## Production Prompt\s*\n+```\n(.*?)```", content, re.DOTALL)
    system_prompt = match.group(1).strip()
    
    # 替换占位符
    if character_id == "xiaolv":
        system_prompt = system_prompt.replace("[姐姐名字]", "小雨")
        system_prompt = system_prompt.replace("[弟弟名字]", "小宇")
    
    # 加载 LLM 配置
    yaml_path = project_root / "server" / "characters" / f"{character_id}.yaml"
    with open(yaml_path) as f:
        config = yaml.safe_load(f)
    llm_config = config["llm"]
    
    # 初始化 Claude 客户端
    client = anthropic.AsyncAnthropic()
    
    test_cases = TEST_CASES[character_id]
    
    passed = 0
    failed = 0
    
    print(f"\n{'=' * 60}")
    print(f"Testing character: {character_id}")
    print(f"Total test cases: {len(test_cases)}")
    print(f"{'=' * 60}\n")
    
    for i, tc in enumerate(test_cases, 1):
        print(f"[{i}/{len(test_cases)}] {tc['description']}")
        print(f"  Input: {tc['input']}")
        
        response = await client.messages.create(
            model=llm_config["model"],
            max_tokens=llm_config["max_tokens"],
            temperature=llm_config["temperature"],
            system=system_prompt,
            messages=[{"role": "user", "content": tc["input"]}],
        )
        output = response.content[0].text
        
        print(f"  Output: {output}")
        
        # 验证
        expected_ok = all(
            re.search(p, output) for p in tc.get("expected_patterns", [])
        )
        forbidden_ok = not any(
            re.search(p, output) for p in tc.get("forbidden_patterns", [])
        )
        
        if expected_ok and forbidden_ok:
            print(f"  ✅ PASSED\n")
            passed += 1
        else:
            print(f"  ❌ FAILED")
            if not expected_ok:
                print(f"     Missing expected: {tc.get('expected_patterns')}")
            if not forbidden_ok:
                print(f"     Contains forbidden: {tc.get('forbidden_patterns')}")
            print()
            failed += 1
        
        # 速率限制
        await asyncio.sleep(0.5)
    
    print(f"\n{'=' * 60}")
    print(f"Results: {passed} passed, {failed} failed")
    print(f"{'=' * 60}\n")
    
    return failed == 0


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--character",
        choices=["xiaohuang", "xiaolv", "all"],
        default="all",
    )
    args = parser.parse_args()
    
    if args.character == "all":
        for char in ["xiaohuang", "xiaolv"]:
            await evaluate_character(char)
    else:
        await evaluate_character(args.character)


if __name__ == "__main__":
    asyncio.run(main())
