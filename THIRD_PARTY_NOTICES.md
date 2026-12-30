# 第三方组件许可与声明

以下许可按各自组件适用。

## Intel PresentMon

- 上游项目：[GameTechDev/PresentMon](https://github.com/GameTechDev/PresentMon)，使用官方 2.5.1 x64 控制台程序采集游戏帧率。
- 许可和第三方声明：[PresentMon-LICENSE.txt](licenses/PresentMon-LICENSE.txt)、[PresentMon-THIRD_PARTY.txt](licenses/PresentMon-THIRD_PARTY.txt)。

## IndexTTS

- 上游项目：[index-tts/index-tts](https://github.com/index-tts/index-tts)。
- 随包组件位于 `runtime/indextts-2.5`，代码和模型附带 bilibili 模型使用许可协议。
- 随包代码协议：[英文原文](licenses/IndexTTS-source-LICENSE.txt)、[中文原文](licenses/IndexTTS-source-LICENSE_ZH.txt)。
- 随包模型协议：[模型目录原文](licenses/IndexTTS-models-LICENSE.txt)。

上述文件均从随包组件原样复制，原目录中的许可文件仍然保留。使用、修改或再分发随包 IndexTTS 及其衍生品时，须遵守对应协议的完整条款；再分发时须保留原始版权声明及协议副本，并确保下游接收者同样遵守协议。本说明不新增原协议之外的授权。

根据随包协议第 4.1(a) 条，对本项目的 IndexTTS 适配声明：

> 该衍生品对原模型所作的任何改动与原模型原始权利人无关，原始权利人对该衍生品不背书、不担保、不承担责任。

分发包含这些组件的源码包或运行包时，应一并保留本文件及对应许可文件。

## BGE 小型中文语义模型

桌面整理使用北京智源人工智能研究院（BAAI）的 [bge-small-zh-v1.5](https://huggingface.co/BAAI/bge-small-zh-v1.5)，按 MIT 许可发布。随包提供转换为 ONNX 格式的编码器、分词器及原模型说明，位于 `runtime/models/bge-small-zh-v1.5/`。
- Codex 账号登录与工作区运行组件：OpenAI Codex，Apache-2.0；随包声明见 [LICENSE](runtime/codex/LICENSE) 与 [NOTICE](runtime/codex/NOTICE)。组件源自 OpenAI 官方 Codex 桌面发行包，仅携带程序文件，不包含用户账号或配置。
