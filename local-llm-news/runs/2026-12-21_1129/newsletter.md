# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [llama.cpp 최신 b13559 릴리스, Quark 모델 추가](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 72시간 내에 20개 릴리스를 발표하며, 최신 버전 b13559에서는 Quark 모델이 추가되었습니다. Quark는 16개 레이어의 하이브리드 구조로, 로컬과 글로벌 레이어의 혼합된 어텐션 방식을 사용합니다. 또한 OpenCL 성능 최적화와 Adreno 850 GPU 지원 개선도 포함되었습니다.

**💡 학우들에게 의미**

CPU와 Mac Apple Silicon 환경에서 llama.cpp 최신 버전을 활용해 Quark 모델을 시험해보는 것을 추천합니다. 특히 Mac Apple Silicon 사용자는 최신 바이너리를 받아 성능 향상을 체감할 수 있습니다.

_GitHub Releases · 도구 업데이트_

## [LoyalAI/loyal-6gb, 27B 파라미터 6.16GB 경량 모델 출시](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI가 27B 파라미터를 가진 ternary 가중치 기반의 경량 모델 loyal-6gb를 공개했다. 모델 파일 크기는 6.16GB로, 기존 16비트 모델 대비 8.7배 작아 노트북, Colab 무료 T4, Mac Apple Silicon 환경에서 실행 가능하다.

**📊 성능 평가**

• IFEval: **91.8** (비교: Qwen 3.8 27B) — 제조사 발표
• IFBench: **75.9** (비교: Qwen 3.8 27B) — 제조사 발표
• τ²-bench: **82.4** (비교: Qwen 3.8 27B) — 제조사 발표
• BFCL v3: **76.2** (비교: Qwen 3.8 27B) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Colab T4: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Mac: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요

**💡 학우들에게 의미**

노트북 CPU 16GB 환경에서는 조건부로 실행 가능하며, Colab 무료 T4와 Mac Apple Silicon에서는 원활히 구동할 수 있다. 6.16GB 용량의 모델 파일을 받아 직접 실행해보고, 도구 호출과 긴 컨텍스트 처리 성능을 체험해 보자.

_Hugging Face · 새 모델_

## [Muse Glimmer 1.5, 30B 로컬서 상용급 코딩 성능](https://arca.live/b/alpaca/192848072)

Muse Glimmer 1.5(30B) 모델이 DGX Spark 환경에서 HumanEval+ 96.3%, LiveCodeBench v6 88.0%의 우수한 코딩 성능을 기록했습니다. 약 18.2GB 메모리 점유로 Mac Apple Silicon 16~32GB 환경에서 조건부 실행 가능하며, 추론 강도 증가 시 성능이 꾸준히 상승하는 특징이 있습니다.

**📊 성능 평가**

• HumanEval+ (xhigh): **96.3%** — 제조사 발표
• HumanEval (xhigh): **98.2%** — 제조사 발표
• LiveCodeBench v6 (xhigh): **88.0%** — 제조사 발표
• LiveCodeBench v6 (low): **80.0%** — 제조사 발표

**💡 학우들에게 의미**

Mac Apple Silicon 16~32GB 사용자는 Muse Glimmer 1.5 30B 모델을 조건부로 실행해보고, 추론 강도를 높여 성능 변화를 체험해보는 것을 추천합니다.

_아카라이브 로컬 채널 · 커뮤니티 후기_
