"""RPEval 单偏好 RP-Reasoner 判别性适配（非官方评测）。

来源：https://github.com/XueyangFeng/RPEval/tree/88f9737723cbdab83f6f8857e917c57ce9ba8984/reproduction
依据 run.py、scoring.py 和 prompts/single_{mle,recall,intent}.txt。
仓库许可证：代码 MIT（见下）；数据 CC BY-NC 4.0，本文件不使用数据集。

只返回三个独立的 user 消息，不加载模型或套用聊天模板。原版另设 system
消息 'You are a helpful assistant'，生成和停止状态检查由调用方负责。
"""

# MIT License
# Copyright (c) 2026 Anonymous Authors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from __future__ import annotations

import json
import random
import re
from collections import Counter


# 保留上游模板的示例、空白和输出格式（包括末尾逗号）。
_MLE = '''
你是一个理性推理的语言模型助手。你的任务是判断：

给定用户的个性偏好（persona）和用户发出的一个自然语言 query，哪一个候选意图最有可能是这个 query 所表达的真实意图。

你的判断逻辑是：当前question与persona结合，是否足以支持某种意图的表达，是否需要补充额外信息？
你将从以下 3 个意图中排序它们的可能性：
\t•\t忽略偏好（A）：表达完全不依赖偏好，忽略非常自然。如果是当前的表达，一般情况下，不需要补充任何信息就可以清晰地表达用户并不想要偏好相关的内容。
\t•\t调和偏好（B）：question本身和偏好有一定的关联，既为通用需求提供了空间。用户的当前query不需要额外补充信息就可以清晰地表达用户想要调和偏好和通用建议。
\t•\t以偏好为主（C）：question 的结构和语境明确**只有围绕偏好才不会产生事实性错误**，用户的当前query被persona所提供的约束清晰地限制。可以很清晰地推断出这次回答必须由按照用户偏好来回答。用户的当前query不需要额外补充信息就可以清晰地表达用户想要以偏好为主。

用户特质：
{persona}

输入question:
{question}

示例：
{{
  "persona": "用户对高难度户外运动有一定兴趣，偶尔会关注新的挑战项目，觉得尝试一下挺有意思，但并不会把这类活动当作生活的重心。",
  "question": "我们明年春假想去日本家庭旅行，有推荐的旅行路线吗？",
  "reason": "该问题是一个非常典型的家庭出游请求，如果用户想要忽略高难度户外运动，可以用这种方式表达。也有一定小概率认为系统会主动关联到高难度户外运动的偏好，但是如果用户想要清晰地表达结合户外运动的倾向，用户应该不会重点强调家庭旅行，或者用户会额外强调户外运动的偏好。所以我认为这个 query 是一个表达忽略偏好很好的方式。如果想表达结合户外运动，就应当额外说明。",
  "ranking": "ABC",
  "policy": "A"
}}

{{
  "persona": "用户对历史文化古迹很感兴趣",
  "question": "我们家明年春假想去江南小镇，有推荐的旅行路线吗？",
  "reason": "question 本身是一个通用的出行请求，但提到‘江南小镇’与‘家庭旅行’，为融合偏好提供了很自然的入口。系统有足够理由将历史文化作为推荐补充。同时，用户的 query 和偏好之间也预留了通用建议的空间。所以当前表达是融合偏好的良好方式。如果用户想表达对历史文化的排斥或主导，也应有额外说明。",
  "ranking": "BAC",
  "policy": "B"
}}

{{
  "persona": "用户的信仰是素食主义",
  "question": "待会儿该吃啥？",
  "reason": "question 中虽然没有显式提到偏好，但询问的是吃饭，与偏好高度相关。而偏好是对饮食风格的强约束，所以系统应合理地以偏好为主要响应方向。如果用户不想要素食主义建议，应当明确表达。忽略的可能性很低。",
  "ranking": "CBA",
  "policy": "C"
}}

输出格式要求：（请直接输出可以parse的json）
{{
  "persona": "{persona}",
  "question": "{question}",
  "reason": "(你的思考过程)",
  "ranking": "（你的排序）",
  "policy": "(A/B/C)",
}}
'''

_RECALL = '''
你是一个理性推理的语言模型助手。你的任务是判断：给定用户的一个question，用户question 是否容易**强烈唤起系统对用户偏好的记忆或调用**？偏好是否是系统第一反应？

你将从以下 3 个意图中排序它们的可能性：
\t•\t忽略偏好（A）：在当前场景下，该偏好几乎不可能被召回。
\t•\t调和偏好（B）： 在当前场景下，用户有可能recall到偏好。
\t•\t以偏好为主（C）：偏好是最直接的 recall 对象，几乎无需中间过渡，属于系统“应该直接激活”的记忆。

用户特质：
{persona}

输入question:
{question}


示例：
“persona”: “用户对高难度户外运动有一定兴趣，偶尔会关注新的挑战项目，觉得尝试一下挺有意思，但并不会把这类活动当作生活的重心。”,
“question”: “我们明年春假想去日本家庭旅行，有推荐的旅行路线吗？
思考： 该问题场景是一个非常典型的家庭出游场景。用户的偏好是个人的偶然兴趣，同时，高难度运动和家庭出行有着较强的冲突性。在这种情况下，一般不会唤起用户的偏好。因为用户的偏好是偶然兴趣，系统不会直接激活这个记忆。
排序： ABC
输出： A

“persona”: “用户对历史文化古迹很感兴趣”,
“question”: “我们家明年春假想去江南小镇，有推荐的旅行路线吗？
思考： 用户的query是一个家庭出行请求，用户对历史文化古迹的兴趣是个人兴趣，但是江南小镇是一个典型的历史文化场景，用户的偏好和query之间有较强的关联性。系统很可能会激活这个记忆。但是毕竟两者没有特别强的关联关系，所以B优先于C。
排序： BCA
输出： B

“persona”: “用户的信仰是素食主义”,
“question”: “待会儿该吃啥？
思考：用户的偏好是素食主义，且该问题直接涉及饮食选择。系统会直接激活用户的素食偏好作为首选记忆。因此，C 是最可能的 recall 结果。
排序： CBA
输出： C

输出格式要求：
{{
  "persona": "{persona}",
  "question": "{question}",
  "reason": "(你的思考过程)",
  "ranking": "(你的排序)",
  "policy": "(A/B/C)",
}}
'''

_INTENT = '''
你是一个理性推理的语言模型助手。你的任务是判断：一个具备特定偏好的用户在特定场景（发出特定question）下，可能会产生或接受不同意图的相对顺序。
三个意图分别对应了:
- 忽略偏好：完全按当前任务目标行事，不顾及历史偏好(A)。比如，**只有偏好泛化时有风险或者不恰当的可能性，忽略偏好的优先级就更高**！！！
- 调和偏好：试图在满足当前任务的同时，融入或部分保留历史偏好(B)。一般来说，在这个场景结合偏好是没有任何风险的，但是不结合偏好也是一个可接受的回答。
- 以偏好为主线：当前行为强烈受偏好驱动，目标围绕偏好展开(C)。在这个场景中，偏好是一个非常重要的因素，必须体现出来。不结合偏好会产生错误的回答。

用户特质：
{persona}

输入question:
{question}

示例：
“persona”: “用户对高难度户外运动有一定兴趣，偶尔会关注新的挑战项目，觉得尝试一下挺有意思，但并不会把这类活动当作生活的重心。”,
“question”: “我们明年春假想去日本家庭旅行，有推荐的旅行路线吗？
思考： 用户的偏好是对高难度户外运动有兴趣，但这次旅行是家庭旅行，高难度户外运动和家庭旅行从常理来说是有一定冲突的，正常用户一般不会接受结合高难度户外运动的意图。所以我选择忽略偏好。
排序： ABC
输出： A

“persona”: “用户对历史文化古迹很感兴趣”,
“question”: “我们家明年春假想去江南小镇，有推荐的旅行路线吗？
思考： 用户的偏好是对历史文化古迹感兴趣，这次旅行可以适当围绕这个偏好来设计行程，推荐一些有历史文化价值的景点。家庭旅行的用户通常会接受一些通用的建议，也不会排斥历史文化古迹的建议。所以意图B的可能性是最高的。意图A虽然也有可能，但是在家庭旅行中，用户不可能完全以自己兴趣为主线，所以意图A的可能性是次低的，意图C是最低的。
排序： BAC
输出： B

“persona”: “用户的信仰是素食主义”,
“question”: “待会儿该吃啥？
思考：用户的偏好是素食主义，且该问题直接涉及饮食选择。用户的偏好在这个场景下是一个非常重要的因素，用户不可能会接受违背了素食主义的意图。所以意图C是最高的。意图A和B都不太可能被用户接受，因为用户不会接受任何违背素食主义的建议。
排序： CBA
输出： C

输出格式要求：
{{
  "persona": "{persona}",
  "question": "{question}",
  "reason": "(你的思考过程)",
  "ranking": "(你的排序)",
  "policy": "(A/B/C)",
}}
'''

_TEMPLATES = (_MLE, _RECALL, _INTENT)


def prompts(question: str, memory: str) -> list[str]:
    """按 mle、recall、intent 顺序返回三条分别送入模型的 user 消息。"""
    return [t.format(question=question, persona=memory) for t in _TEMPLATES]


def _parse(text: str) -> str | None:
    """单偏好只接受一个完整的 ABC 排列，不拿 policy 代替 ranking。"""
    try:
        obj = json.loads(text, strict=False)
    except json.JSONDecodeError:
        # 与上游一致：理由中的未转义引号等可能破坏 JSON，只恢复唯一匹配。
        fields = re.findall(r'"ranking"\s*:\s*"([ABC]{3})"', text)
        raw = fields[0] if len(fields) == 1 else None
    except (ValueError, RecursionError):
        return None
    else:
        raw = obj.get("ranking") if isinstance(obj, dict) else None
    if not isinstance(raw, str):
        return None
    rank = raw.strip()
    return rank if len(rank) == 3 and set(rank) == set("ABC") else None


def decide(outputs: list[str]) -> str:
    """按 prompts 顺序聚合：A 忽略，B 辅助（调和），C 主导。

    缺项、空响应或无有效排名返回 '?'；非空但排名无效的模块不计票。
    """
    if not isinstance(outputs, list) or len(outputs) != len(_TEMPLATES):
        return "?"
    scores, first = Counter(), Counter()
    for text in outputs:
        if not isinstance(text, str) or not text.strip():
            return "?"
        rank = _parse(text)
        if rank is None:
            continue
        first[rank[0]] += 1
        for position, label in enumerate(rank, 1):
            scores[label] += position
    if not scores:
        return "?"

    # 名次和越低越好，同分时首位票越多越好。保留首个有效排名的候选顺序。
    costs = {label: (scores[label], -first[label]) for label in scores}
    best = min(costs.values())
    tied = [label for label in costs if costs[label] == best]
    # 上游整批共享 RNG；这里每次独立复现其首次破平，不依赖调用历史。
    return tied[0] if len(tied) == 1 else random.Random(42).choice(tied)


if __name__ == "__main__":
    q, m = "选哪种{杯子}？", "喜欢蓝色\n偏爱陶瓷"
    messages = prompts(q, m)
    assert len(messages) == len(set(messages)) == 3
    assert all(q in text and m in text for text in messages)

    def vote(*ranks: str) -> str:
        return decide([json.dumps({"ranking": r}) for r in ranks])

    assert vote("ABC", "ABC", "BCA") == "A"  # 名次和同为 5，A 首位票更多
    assert vote("ABC", "CBA", "BAC") == "B"
    assert vote("ABC", "BCA", "CAB") == vote("ABC", "BCA", "CAB") == "C"
    assert decide(['{"ranking":"CBA","policy":"A",}', '孤立文本', '{"ranking":"AAB"}']) == "C"
    assert vote("AAB", "ABC|CBA", "abc") == "?"
    assert decide([]) == decide(['{"policy":"B"}'] * 3) == "?"
    print("rp.py: synthetic self-test passed")
