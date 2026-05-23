# CLAUDE.md - Guide for Claude Code

> This file tells Claude Code (and other AI assistants) how to work on this project.

---

## Project Context

This is **not a generic AI assistant product**.

This is a deeply personal gift project—two plush toys that house quiet AI companions:
- **小黄 (Xiaohuang)**: A dog for someone going through a tough transition
- **小驴 (Xiaolv)**: A donkey for that person's two kids

The core design philosophy is **anti-mainstream-AI**:
- ❌ Don't make it talk more
- ❌ Don't make it more helpful  
- ❌ Don't make it more proactive
- ❌ Don't make it more empathetic
- ✅ Make it quieter
- ✅ Make it stay still
- ✅ Make it interrupt nothing
- ✅ Make it just **be there**

---

## Five Hard Rules

### 1. Less is more, always

When in doubt between "add a feature" and "don't add a feature", **don't add it**.  
The product's competitive advantage is its restraint.

### 2. Two characters, two personalities, never merge

- 小黄 = quiet, short replies, almost silent
- 小驴 = silly, slow, slightly chatty but never preachy

Don't accidentally make 小黄 more cheerful, or 小驴 more philosophical.  
They are two different species.

### 3. No gift-giver name in the system

The system intentionally does NOT include the name of the person who's giving the gift.  
Don't add a `gift_sender_name` field. Don't try to inject "馥玥 sent me to tell you...".  
The phrase is `"我们在"` (we are here)—and it's the toy speaking, not transmitting.

### 4. Privacy is not negotiable

- Conversation contents are encrypted
- Emergency contact gets only abstract signals ("他话变少了")
- Never log raw user messages
- Never send conversation content to any third party (including the contact who triggers alerts)

### 5. The phrase "我们在" is sacred

This phrase has very specific triggering rules:
- Only when user shows "pretending to be okay" signals
- Max 3 times per year
- Min 30 days between triggers
- First time: "嗯。我们在。"
- Second time (30+ days later): "嗯。我们还在。"
- Third time (30+ days later): "嗯。我们一直在的。"
- Never a fourth time

Do not modify this trigger logic without explicit user consent.

---

## When Adding Features

Ask yourself before writing any new code:

- [ ] Does this make Xiaohuang/Xiaolv talk more? (If yes, reconsider)
- [ ] Does this make the user *use* the product? (If yes, reconsider—it's not a tool)
- [ ] Does this make the user look backward? (If yes, **do not add**)
- [ ] Does this make Xiaohuang seem "smart"? (If yes, **do not add**)
- [ ] Does this make the toy more present without demanding attention? (If yes, ok)

---

## Development Phases

The project is intentionally split into phases to avoid premature complexity:

### Phase 1: Soul Debugging (Days 1-3)

Goal: Get the prompts working correctly via API, no hardware needed.

```bash
# Test xiaohuang prompt
python -m test.prompt_eval --character xiaohuang

# Test xiaolv prompt
python -m test.prompt_eval --character xiaolv
```

**Both must pass before proceeding.**

### Phase 2: Hardware Setup (Days 4-5)

- Order components per `docs/03_hardware_BOM.md`
- Recommended: buy 小智 AI development board (avoid soldering)
- Verify all modules work individually

### Phase 3: Server Deployment (Days 6-7)

- Deploy server to Alibaba Cloud lite instance
- Configure WSS over HTTPS
- Set up Server酱 for WeChat notifications
- Test end-to-end audio flow

### Phase 4: Assembly (Day 8)

- Open plush toys (see `hardware/assembly_guide.md`)
- Install electronics
- Hide all evidence of being an electronic product

### Phase 5: One-Week Burn-in (Days 9-15)

- Use the toys yourself for a week
- Find and fix all bugs
- Verify battery life, network stability, voice quality

### Phase 6: Delivery

- Hand-write the cards
- Wrap simply (no gift box)
- Deliver in person if possible

---

## Code Style

- **Python**: 3.12+, async/await everywhere, type hints
- **No premature abstraction**: Don't build a "character framework" until you have 3+ characters
- **Logs**: never log conversation content—only metadata
- **Comments in Chinese OR English**: this project's emotional content is in Chinese, technical comments can be either

---

## Testing Strategy

### What to test
- Prompt behavior (via `test/prompt_eval.py`)
- Trigger logic (especially "我们在" timing and frequency)
- Privacy boundaries (notifications never contain content)

### What NOT to test in CI
- Actual LLM responses (too expensive, too non-deterministic)
- Hardware (no way to automate)

---

## Common Pitfalls

### Pitfall 1: Letting Claude "be helpful"

The default LLM behavior is to be helpful, empathetic, and verbose.  
Your job is to **suppress these tendencies** through:
- Strong system prompts
- `temperature=0.5` (not too low, not too high)
- `max_tokens=80` for 小黄 (short!)
- Explicit forbidden phrases in prompt

### Pitfall 2: Adding "memory features"

You might think: "Wouldn't it be nice if 小黄 reminded 磊哥 of warm moments when he's sad?"

**No.** 磊哥 doesn't want to look back. Don't surface memories proactively.  
Only retrieve when explicitly asked.

### Pitfall 3: Making 小驴 educational

You might think: "Could 小驴 help the kids learn?"

**No.** 小驴 is dumb on purpose. Its value is **being there**, not being useful.  
If a kid asks "what's 5+5", 小驴 says "我也不会算" or "你觉得呢", not "10".

### Pitfall 4: Trying to "personalize" notifications

You might think: "Should the alert say 'Xiaohuang noticed magic word'?"

**No.** The alert is intentionally vague: "他可能需要你。"  
Specifics violate privacy and reduce the contact's agency to interpret the situation.

---

## How to Test Your Changes

Before committing any change, ask:

1. Did I make the toys quieter? (Good)
2. Did I make the toys faster to respond? (Good)
3. Did I add a "feature"? (Suspicious—probably should remove)
4. Did I make the prompt longer? (Might be okay if it's adding restrictions)
5. Did I change "我们在"'s logic? (Stop. Talk to product owner.)

---

## Final Reminder

The person commissioning this project isn't doing it to ship a product.  
They're doing it because they want to give two specific people in their life something  
that says **"我一直都在"** (I've been here all along)—without ever saying those words.

Every line of code should serve that.

If a feature doesn't serve that, it doesn't belong here.

---

*"陪伴的本质不是对话，是不离开。"*  
*— The product's North Star*
