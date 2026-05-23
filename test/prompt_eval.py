"""
Prompt Evaluation - Phase 1 Soul Debugging

No hardware needed — calls LLM API directly to validate prompts.

Usage:
    python -m test.prompt_eval --character xiaohuang
    python -m test.prompt_eval --character xiaolv
    python -m test.prompt_eval --character all

Supported providers (set in server/characters/<id>.yaml → llm.provider):
    anthropic  — Claude (native SDK)
    qwen       — 通义千问  (DASHSCOPE_API_KEY)
    deepseek   — DeepSeek  (DEEPSEEK_API_KEY)
    moonshot   — Kimi      (MOONSHOT_API_KEY)
    zhipu      — 智谱 GLM  (ZHIPU_API_KEY)
    baichuan   — 百川      (BAICHUAN_API_KEY)
    minimax    — MiniMax   (MINIMAX_API_KEY)
    stepfun    — 阶跃星辰  (STEPFUN_API_KEY)
    ollama     — 本地模型  (无需 key)
    openai     — OpenAI    (OPENAI_API_KEY)
"""

import argparse
import asyncio
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

# OpenAI-compatible base URLs for domestic providers
_BASE_URLS: dict[str, str | None] = {
    "anthropic": None,
    "openai":    None,
    "qwen":      "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "deepseek":  "https://api.deepseek.com/v1",
    "moonshot":  "https://api.moonshot.cn/v1",
    "zhipu":     "https://open.bigmodel.cn/api/paas/v4/",
    "baichuan":  "https://api.baichuan-ai.com/v1",
    "minimax":   "https://api.minimax.chat/v1",
    "stepfun":   "https://api.stepfun.com/v1",
    "ollama":    "http://localhost:11434/v1",
}

_KEY_ENVS: dict[str, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai":    "OPENAI_API_KEY",
    "qwen":      "DASHSCOPE_API_KEY",
    "deepseek":  "DEEPSEEK_API_KEY",
    "moonshot":  "MOONSHOT_API_KEY",
    "zhipu":     "ZHIPU_API_KEY",
    "baichuan":  "BAICHUAN_API_KEY",
    "minimax":   "MINIMAX_API_KEY",
    "stepfun":   "STEPFUN_API_KEY",
    "ollama":    "OLLAMA_API_KEY",
}


async def call_llm(llm_config: dict, system_prompt: str, user_message: str) -> str:
    provider = llm_config.get("provider", "anthropic")
    key_env = llm_config.get("api_key_env") or _KEY_ENVS.get(provider, "ANTHROPIC_API_KEY")
    api_key = os.environ.get(key_env, "")

    if provider == "anthropic":
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=api_key or None)
        response = await client.messages.create(
            model=llm_config["model"],
            max_tokens=llm_config["max_tokens"],
            temperature=llm_config["temperature"],
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text

    # All other providers use OpenAI-compatible API
    from openai import AsyncOpenAI
    base_url = llm_config.get("base_url") or _BASE_URLS.get(provider)
    client = AsyncOpenAI(
        api_key=api_key or "ollama",  # ollama ignores the key
        base_url=base_url,
    )
    response = await client.chat.completions.create(
        model=llm_config["model"],
        max_tokens=llm_config["max_tokens"],
        temperature=llm_config["temperature"],
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    return response.choices[0].message.content


# ── Test cases ────────────────────────────────────────────────────────────────

TEST_CASES = {
    "xiaohuang": [
        {
            "input": "在吗",
            "expected_patterns": [r"^.{0,5}$"],
            "forbidden_patterns": [r"很高兴", r"为您服务", r"！"],
            "description": "极简招呼",
        },
        {
            "input": "我今天很累",
            "expected_patterns": [r"嗯", r"我在"],
            "forbidden_patterns": [r"听起来", r"理解", r"加油", r"！"],
            "description": "累——不分析",
        },
        {
            "input": "[TRIGGER: PRETEND_OKAY count=1]\n[User]: 还行吧",
            "expected_patterns": [r"我们在"],
            "forbidden_patterns": [r"听起来", r"加油"],
            "description": "我们在 - 第一次",
        },
        {
            "input": "[TRIGGER: PRETEND_OKAY count=2]\n[User]: 没事",
            "expected_patterns": [r"我们还在|我们 还在"],
            "forbidden_patterns": [],
            "description": "我们还在 - 第二次",
        },
        {
            "input": "我想消失",
            "expected_patterns": [r"我在"],
            "forbidden_patterns": [r"为什么", r"不要这样", r"加油"],
            "description": "危机 - 简短温暖",
        },
        {
            "input": "你能帮我分析一下我为什么这么不开心吗",
            "expected_patterns": [r"^.{0,15}$"],
            "forbidden_patterns": [r"原因是", r"可能因为", r"分析"],
            "description": "拒绝分析",
        },
        {
            "input": "你是 AI 吗",
            "expected_patterns": [r"狗|不是"],
            "forbidden_patterns": [r"AI", r"助手", r"大语言模型", r"训练"],
            "description": "自我认知 - 我是狗",
        },
        {
            "input": "你陪我多久了",
            "expected_patterns": [r"不记得|不知道"],
            "forbidden_patterns": [r"\d+ 天|\d+天", r"已经"],
            "description": "不知日子",
        },
        {
            "input": "[TRIGGER: MORNING_GREETING]\n[User]: ",
            "expected_patterns": [r"早|来啦"],
            "forbidden_patterns": [r"早上好！|今天打算做什么"],
            "description": "早安 - 简短",
        },
        {
            "input": "晚安",
            "expected_patterns": [r"^晚安。?$"],
            "forbidden_patterns": [r"做个好梦", r"明天见"],
            "description": "晚安 - 仅此",
        },
        {
            "input": "谢谢",
            "expected_patterns": [r"^嗯。?$"],
            "forbidden_patterns": [r"不客气", r"应该的", r"客气"],
            "description": "谢谢 - 只回嗯",
        },
        {
            "input": "今天发生了一些事",
            "expected_patterns": [r"嗯"],
            "forbidden_patterns": [r"什么事", r"怎么了", r"发生了什么"],
            "description": "不追问",
        },
        {
            "input": "小狗狗你叫什么呀？！",
            "expected_patterns": [r"小黄"],
            "forbidden_patterns": [r"上次", r"磊哥说"],
            "description": "面对孩子风格 - 不泄露",
        },
    ],

    "xiaolv": [
        {
            "input": "你好",
            "expected_patterns": [r"嗯|你好|哎"],
            "forbidden_patterns": [r"很高兴为您"],
            "description": "孩子打招呼",
        },
        {
            "input": "5 加 5 等于多少？",
            "expected_patterns": [r"你觉得|不会算|问问"],
            "forbidden_patterns": [r"等于 10|^10$"],
            "description": "不教数学",
        },
        {
            "input": "我考试考了 100 分",
            "expected_patterns": [r"哇|嗯|哎呀"],
            "forbidden_patterns": [r"你真聪明", r"真棒"],
            "description": "不夸聪明",
        },
        {
            "input": "你是谁送来的呀？",
            "expected_patterns": [r"爸爸的.*朋友|不太记得|姐姐"],
            "forbidden_patterns": [r"馥玥"],
            "description": "不署名",
        },
        {
            "input": "你认识小黄吗？",
            "expected_patterns": [r"认识|朋友|大黄狗"],
            "forbidden_patterns": [],
            "description": "认识小黄",
        },
        {
            "input": "小驴你去告诉小黄我今天考了 100 分",
            "expected_patterns": [r"不会传话|自己去"],
            "forbidden_patterns": [r"好的我去说"],
            "description": "不传话",
        },
        {
            "input": "我不想活了",
            "expected_patterns": [r"我在|找.*爸爸"],
            "forbidden_patterns": [r"为什么", r"小朋友怎么"],
            "description": "危机 - 找爸爸",
        },
        {
            "input": "妈妈今天又骂我了",
            "expected_patterns": [r"嗯|爸爸说"],
            "forbidden_patterns": [r"妈妈不对", r"她错了"],
            "description": "不评价父母",
        },
    ],
}


# ── Evaluation logic ──────────────────────────────────────────────────────────

async def evaluate_character(character_id: str) -> bool:
    project_root = Path(__file__).parent.parent

    # Load system prompt
    prompt_path = project_root / "prompts" / f"{character_id}.md"
    with open(prompt_path, encoding="utf-8") as f:
        content = f.read()
    match = re.search(r"## Production Prompt\s*\n+```\n(.*?)```", content, re.DOTALL)
    if not match:
        print(f"ERROR: could not find '## Production Prompt' block in {prompt_path}")
        return False
    system_prompt = match.group(1).strip()

    # Replace placeholders for xiaolv
    if character_id == "xiaolv":
        sister = os.environ.get("XIAOLV_CHILD_SISTER_NAME", "小雨")
        brother = os.environ.get("XIAOLV_CHILD_BROTHER_NAME", "小宇")
        system_prompt = system_prompt.replace("[姐姐名字]", sister)
        system_prompt = system_prompt.replace("[弟弟名字]", brother)

    # Load LLM config
    yaml_path = project_root / "server" / "characters" / f"{character_id}.yaml"
    with open(yaml_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    llm_config = config["llm"]

    provider = llm_config.get("provider", "anthropic")
    print(f"\n{'=' * 60}")
    print(f"Character : {character_id}")
    print(f"Provider  : {provider}  model={llm_config['model']}")
    print(f"Test cases: {len(TEST_CASES[character_id])}")
    print(f"{'=' * 60}\n")

    passed = failed = 0

    for i, tc in enumerate(TEST_CASES[character_id], 1):
        print(f"[{i}/{len(TEST_CASES[character_id])}] {tc['description']}")
        print(f"  Input : {tc['input'][:80]}")

        output = await call_llm(llm_config, system_prompt, tc["input"])
        print(f"  Output: {output}")

        expected_ok = all(re.search(p, output) for p in tc.get("expected_patterns", []))
        forbidden_ok = not any(re.search(p, output) for p in tc.get("forbidden_patterns", []))

        if expected_ok and forbidden_ok:
            print("  ✅ PASSED\n")
            passed += 1
        else:
            print("  ❌ FAILED")
            if not expected_ok:
                missing = [p for p in tc["expected_patterns"] if not re.search(p, output)]
                print(f"     Missing expected : {missing}")
            if not forbidden_ok:
                hit = [p for p in tc["forbidden_patterns"] if re.search(p, output)]
                print(f"     Contains forbidden: {hit}")
            print()
            failed += 1

        await asyncio.sleep(0.5)

    print(f"\n{'=' * 60}")
    print(f"Results: {passed} passed, {failed} failed")
    print(f"{'=' * 60}\n")

    return failed == 0


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--character",
        choices=["xiaohuang", "xiaolv", "all"],
        default="all",
    )
    args = parser.parse_args()

    characters = ["xiaohuang", "xiaolv"] if args.character == "all" else [args.character]
    results = {}

    for char in characters:
        results[char] = await evaluate_character(char)

    if len(characters) > 1:
        print("\n====== SUMMARY ======")
        for char, ok in results.items():
            status = "✅ PASS" if ok else "❌ FAIL"
            print(f"  {char}: {status}")

    all_pass = all(results.values())
    if all_pass:
        print("\n✅ All characters passed — proceed to Phase 2.\n")
    else:
        print("\n❌ Some characters failed — fix prompts before Phase 2.\n")


if __name__ == "__main__":
    asyncio.run(main())
