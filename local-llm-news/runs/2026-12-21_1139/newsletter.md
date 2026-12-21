# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [27B 파라미터 6GB 용량 로컬 AI 모델 'Loyal 6GB'](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI가 27B 파라미터를 가진 ternary 가중치 기반 로컬 AI 모델 'Loyal 6GB'를 공개했다. 모델 파일 크기는 6.16GB로, 노트북 CPU 16GB 환경에서는 조건부로 실행 가능하며 Colab 무료 T4와 Mac Apple Silicon 환경에서는 실행 가능하다.

**📊 성능 평가**

• Instruction following (IFEval): **91.8** (비교: Qwen 3.8 27B 91.3) — 제조사 발표
• Instruction following (new rules, IFBench): **75.9** (비교: Qwen 3.8 27B 71.0) — 제조사 발표
• Solving user problems (τ²-bench): **82.4** (비교: Qwen 3.8 27B 80.6) — 제조사 발표
• Completing tasks (τ³-bench): **84.2** (비교: Qwen 3.8 27B 72.8) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — 27B(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Colab T4: 가능 — 27B(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Mac: 가능 — 27B(파일 6.16GB) 기준 약 7.7GB 필요

**💡 학우들에게 의미**

노트북 CPU 16GB 환경에서는 조건부로, Colab 무료 T4와 Mac Apple Silicon에서는 원활히 실행 가능하므로 6GB 용량의 이 모델을 받아 직접 로컬에서 AI 비서 기능을 체험해보는 것을 추천한다.

_Hugging Face · 새 모델_

## [llama.cpp 최신 b13559 릴리스, Quark 모델 추가](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 b13559 릴리스를 포함해 20개 버전을 연속 공개했습니다. 이번 b13559에서는 16층 하이브리드 Quark 모델이 추가되었고, OpenCL 성능 최적화와 Adreno 850 GPU 지원 개선도 이루어졌습니다.

**💡 학우들에게 의미**

Quark 모델은 1M 컨텍스트를 지원하는 하이브리드 구조로, 최신 llama.cpp 엔진에서 실험해볼 만합니다. Mac Apple Silicon과 CPU 환경에서 최신 바이너리를 받아 직접 실행해보는 것을 추천합니다.

_GitHub Releases · 도구 업데이트_

## [Ollama v0.40.25 릴리스, Mistral 5·muse-glimmer-1.5 추가](https://github.com/ollama/ollama/releases/tag/v0.40.25)

Ollama가 v0.40.25 버전으로 업데이트되어 Mistral 5 모델의 양자화된 trunk와 muse-glimmer-1.5 모델을 지원합니다. 또한 headless Linux에서 브라우저 로그인 생략 기능과 llama.cpp 버전 업그레이드가 포함되었습니다.

**💡 학우들에게 의미**

Ollama 최신 버전은 Mistral 5와 muse-glimmer-1.5 같은 신모델을 쉽게 로컬에서 실행할 수 있게 해줍니다. AI 교육과정 학생들은 업데이트된 Ollama를 설치해 다양한 모델을 시험해보는 것을 추천합니다.

_GitHub Releases · 도구 업데이트_

## [SmolSwarm-9B: 9B 파라미터 협업형 LLM 공개](https://huggingface.co/HuggingFaceSwarms/SmolSwarm-9B)

HuggingFaceSwarms에서 9.4B 파라미터의 SmolSwarm-9B 모델을 공개했습니다. 이 모델은 4명 팀 단위로 협업하며 문제를 해결하도록 훈련되어, 기존 Qwen3.5-9B 대비 수학 문제 해결 능력과 속도가 크게 향상되었습니다. 저장소 용량은 약 18.8GB이며, 노트북 CPU 16GB, Colab 무료 T4, Mac Apple Silicon 환경에서 4비트 양자화본으로 실행 가능합니다.

**📊 성능 평가**

• AoPS-400 Team@4: **76.0%** (비교: Qwen3.5-9B 67.7%) — 제조사 발표
• AoPS-400 Solo: **58.0%** (비교: Qwen3.5-9B 50.5%) — 제조사 발표
• SmallMath-600 Team@4: **85.2%** (비교: Qwen3.5-9B 80.5%) — 제조사 발표
• SmallMath-600 Solo: **73.8%** (비교: Qwen3.5-9B 69.9%) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟢 노트북 CPU 16GB: 가능 — 9B(전체 9.4B, 4비트 양자화) 기준 약 5.6GB 필요
🟢 Colab T4: 가능 — 9B(전체 9.4B, 4비트 양자화) 기준 약 5.6GB 필요
🟢 Mac: 가능 — 9B(전체 9.4B, 4비트 양자화) 기준 약 5.6GB 필요

**💡 학우들에게 의미**

9.4B 파라미터의 SmolSwarm-9B는 4명 협업 팀으로 문제를 푸는 독특한 구조로, 노트북 CPU 16GB, Colab 무료 T4, Mac Apple Silicon 환경에서 4비트 양자화본으로 실행할 수 있습니다. AI 교육과정 학생이라면 이 모델을 받아 팀 단위 협업 실험을 해보며 협업형 LLM의 가능성을 체험해보길 권합니다.

_Hugging Face · 새 모델_
