# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [LoyalAI의 27B 파라미터 6.2GB 경량 모델 공개](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI가 26.9B 파라미터의 ternary 가중치 기반 경량 모델 loyal-6gb를 공개했다. 모델 파일 크기는 6.16GB로, 기존 16비트 모델 대비 8.7배 작아 노트북, Colab, Mac 환경에서 실행 가능하다. 벤치마크에서 기존 27B 모델들보다 높은 성능을 보였다.

**📊 성능 평가**

• IFEval: **91.8** (비교: Qwen 3.8 27B(91.3)) — 제조사 발표
• IFBench: **75.9** (비교: Qwen 3.8 27B(71.0)) — 제조사 발표
• τ²-bench: **82.4** (비교: Qwen 3.8 27B(80.6)) — 제조사 발표
• BFCL v3: **76.2** (비교: Qwen 3.8 27B(71.2)) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Colab T4: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Mac: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요

**💡 학우들에게 의미**

노트북 CPU 16GB 환경에서도 조건부로 실행 가능하므로, 6.16GB 용량의 loyal-6gb 모델을 받아 직접 사용해보며 ternary 가중치 기반 경량 모델의 성능과 효율을 체험해보자.

_Hugging Face · 새 모델_

## [llama.cpp 최신 b13559 릴리스, Quark 모델 추가](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 b13559 릴리스에서 Quark 모델을 추가하며 CPU와 Mac 환경에서 실행 기반을 강화했습니다. Quark는 16개 레이어의 하이브리드 구조로, 1M 컨텍스트 체크포인트에 YaRN을 사용합니다. 또한 OpenCL 성능 최적화와 Adreno 850 GPU 지원 개선도 포함되었습니다.

**💡 학우들에게 의미**

CPU 16GB 노트북, Colab 무료 T4, Mac Apple Silicon 사용자들은 최신 llama.cpp 릴리스를 통해 Quark 모델을 포함한 다양한 최적화 기능을 경험할 수 있습니다. 직접 최신 바이너리를 받아 실행해보며 성능 변화를 확인해보세요.

_GitHub Releases · 도구 업데이트_

## [Mistral-5-nano: 6.7B 활성 파라미터 최신 모델](https://ollama.com/library/mistral-5-nano)

Mistral-5-nano는 95B 전체 파라미터 중 6.7B 활성 파라미터를 가진 최신 오픈 웨이트 모델로, 1백만 토큰의 긴 문맥과 텍스트·이미지 입력을 지원합니다. AI 지능 지수 35.6점으로 Mistral Large 4보다 우수하며, 다양한 에이전트 작업에서 뛰어난 성능을 보입니다. 다만, 53GB 파일 크기로 노트북 CPU 16GB, Colab 무료 T4, Mac Apple Silicon 환경에서는 실행이 어렵습니다.

**📊 성능 평가**

• Artificial Analysis Intelligence Index v5.0.2: **35.6** (비교: Mistral Large 4) — 제조사 발표
• Hard real-world agentic tasks: **66.7%** (비교: Mistral Large 4 27.6%) — 제조사 발표
• Mistral monorepo PRs (pass@1): **68.3%** (비교: Mistral Large 4 60.5%) — 제조사 발표
• Artificial Analysis Cyber Index: **64** (비교: Kimi K3.1 Pro (30배 크기)) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🔴 노트북 CPU 16GB: 어려움 — mistral-5-nano(파일 53GB) 기준 약 54.5GB 필요
🔴 Colab T4: 어려움 — mistral-5-nano(파일 53GB) 기준 약 54.5GB 필요
🔴 Mac: 어려움 — mistral-5-nano(파일 53GB) 기준 약 54.5GB 필요

**💡 학우들에게 의미**

Mistral-5-nano는 최신 고성능 모델로, 6.7B 활성 파라미터 크기임에도 파일 크기가 커 노트북이나 Colab 무료 T4, Mac에서 직접 실행은 어렵습니다. AI 교육과정 학생은 클라우드 환경이나 고성능 PC에서 체험하거나, 향후 더 작은 양자화 버전을 주목해 보세요.

_Ollama · 새 모델 · 독립 평가 데이터: Artificial Analysis (https://artificialanalysis.ai/)_

## [Muse Glimmer 1.5, 30B 코딩 성능과 메모리 효율 우수](https://arca.live/b/alpaca/192848072)

Muse Glimmer 1.5 (30B)는 DGX Spark 환경에서 HumanEval+ 96.3%, LiveCodeBench v6 88.0%의 높은 코딩 정확도를 기록했습니다. 약 18.2GB 메모리를 사용하며, 추론 강도에 따라 성능이 꾸준히 향상되는 특징이 있습니다.

**📊 성능 평가**

• HumanEval+: **96.3%** — 커뮤니티 측정
• LiveCodeBench v6: **88.0%** — 커뮤니티 측정
• HumanEval: **98.2%** — 커뮤니티 측정
• LiveCodeBench v6 (low): **80.0%** — 커뮤니티 측정

**💡 학우들에게 의미**

약 18.2GB 메모리 점유로 Mac Apple Silicon 16~32GB 환경에서 조건부 실행 가능하며, 노트북 CPU 16GB나 Colab 무료 T4에서는 어려울 수 있습니다. 코딩 성능이 뛰어난 30B 모델을 활용해 로컬 코딩 워크플로우를 경험해보세요.

_아카라이브 로컬 채널 · 커뮤니티 후기_
