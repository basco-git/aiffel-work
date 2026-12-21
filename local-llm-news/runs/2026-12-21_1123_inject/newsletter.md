# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [llama.cpp 최신 b13559 릴리스, CPU·Mac 지원 강화](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 b13559 버전을 포함해 20개의 릴리스를 발표하며 CPU와 Mac에서 실행 가능한 기반 엔진을 강화했습니다. 이번 업데이트는 Quark 모델 추가와 OpenCL 성능 최적화 등이 포함되어 있습니다. 다만, 모델 파라미터 수와 파일 크기 정보는 제공되지 않아 환경별 실행 가능성 판단은 어렵습니다.

**💡 학우들에게 의미**

llama.cpp 최신 릴리스는 CPU와 Mac 환경에서 실행 기반을 더욱 견고히 했으나, 구체적인 모델 크기 정보가 없어 자신의 환경에 맞는 모델 선택은 추가 정보 확인 후 진행해야 합니다.

_GitHub Releases · 도구 업데이트_

## [LoyalAI/loyal-6gb, 27B 파라미터 6.2GB 용량 모델 출시](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI가 26.9B 파라미터의 ternary 양자화 모델 loyal-6gb를 6.16GB 크기로 공개했다. 기존 16비트 모델 대비 8.7배 작아 노트북 등 로컬 환경에서 실행 가능하며, 다양한 벤치마크에서 우수한 성능을 보인다.

**📊 성능 평가**

• IFEval: **91.8** (비교: Qwen 3.8 27B) — 제조사 발표
• IFBench: **75.9** (비교: Qwen 3.8 27B) — 제조사 발표
• τ²-bench: **82.4** (비교: Qwen 3.8 27B) — 제조사 발표
• BFCL v3: **76.2** (비교: Qwen 3.8 27B) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🔴 노트북 CPU 16GB: 어려움 — 파라미터 약 26.9B (Q4 기준 15B 초과)
🟡 Colab T4: 조건부 — 파라미터 약 26.9B (Q4 기준 15~24B 구간)
🟡 Mac: 조건부 — 파라미터 약 26.9B (Q4 기준 15~32B 구간)

**💡 학우들에게 의미**

26.9B 파라미터 대형 모델이지만 6.2GB 용량으로 압축되어 Colab 무료 T4와 Mac Apple Silicon에서 조건부 실행 가능하다. CPU 16GB 환경은 어려우니 GPU 환경에서 먼저 시도해보자.

_Hugging Face · 새 모델_

## [Mistral-5-nano, 6.7B 파라미터로 텍스트·이미지 지원](https://ollama.com/library/mistral-5-nano)

Mistral-5-nano는 95B 전체 파라미터 중 6.7B 활성 파라미터를 가진 최신 모델로, 텍스트와 이미지 입력을 지원하며 1백만 토큰의 긴 문맥을 처리합니다. Artificial Analysis 평가에서 35.6점으로 높은 효율성과 성능을 보이며, Colab 무료 T4 환경에서 실행 가능할 것으로 판단됩니다.

**📊 성능 평가**

• Artificial Analysis Intelligence Index v5.0.2: **35.6** (비교: Mistral 5 Flash 40.4) — 제조사 발표
• Hard real-world agentic tasks: **66.7%** (비교: Mistral Large 4 27.6%) — 제조사 발표
• Mistral monorepo PRs (pass@1): **68.3%** (비교: Mistral Large 4 60.5%) — 제조사 발표
• Artificial Analysis Cyber Index: **64** (비교: Kimi K3.1 Pro 64) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — 6.7B 파라미터, Q4 기준 약 4GB 이상 필요 예상, 16GB RAM 환경에서 느릴 수 있음
🟢 Colab T4: 가능 — 6.7B 파라미터, Q4 기준 약 4GB VRAM 필요, Colab T4 15GB VRAM 충분
🟢 Mac: 가능 — 6.7B 파라미터, Q4 기준 약 4GB 이상 필요, Mac Apple Silicon 16~32GB에서 가능

**💡 학우들에게 의미**

Mistral-5-nano는 6.7B 활성 파라미터로 Colab 무료 T4와 Mac Apple Silicon에서 무리 없이 실행 가능하며, 텍스트와 이미지 입력을 활용해 다양한 AI 과제를 실습해 볼 수 있습니다.

_Ollama · 새 모델 · 독립 평가 데이터: Artificial Analysis (https://artificialanalysis.ai/)_

## [Ai2 molmoweb2, 웹 작업용 2B~27B 에이전트 공개](https://ollama.com/library/molmoweb2)

Allen Institute for AI(Ai2)가 웹 자동화용 오픈 소스 에이전트 molmoweb2를 2B, 4B, 9B, 27B 4가지 크기로 공개했다. 각 모델은 웹사이트에서 스크린샷을 읽고 작업을 수행하며, 9B 모델부터 Ollama로 쉽게 로컬 실행 가능하다.

**📊 성능 평가**

• Online-Mind2Web task success MolmoWeb2 2B: **45.1%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 4B: **60.3%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 9B: **66.8%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 27B: **75.3%** — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟢 노트북 CPU 16GB: 가능 — 2B(2.0GB~2.6GB), 4B(3.4GB~4.4GB), 9B(6.6GB~9.8GB) 모두 8B 이하 또는 9B는 조건부 가능 범위 내임
🟢 Colab T4: 가능 — 2B~9B 모델 VRAM 요구량 2.0GB~9.8GB로 14B 이하 가능 범위임
🟡 Mac: 조건부 — 9B(6.6GB~9.8GB)까지는 가능, 27B(18GB~23GB)는 32GB Mac에서 조건부 가능

**💡 학우들에게 의미**

웹 자동화에 관심 있는 AI 교육생은 9B 모델부터 시작해 Ollama와 함께 로컬에서 실습해보길 권장한다. 27B 모델은 고성능 환경에서만 시도 가능하다.

_Ollama · 새 모델_

## [Ollama v0.40.25, 로컬 실행 도구 기능 강화](https://github.com/ollama/ollama/releases/tag/v0.40.25)

Ollama가 v0.40.25로 업데이트되며 Mistral 5 모델의 양자화된 trunk import를 지원하고, headless Linux에서 브라우저 로그인 과정을 건너뛰는 기능이 추가됐다. 또한 llama.cpp 버전이 올라가고 muse-glimmer-1.5 모델이 새롭게 포함되었다.

**💡 학우들에게 의미**

Ollama 최신 버전은 로컬 LLM 실행 환경을 더 편리하게 만들어, Mac Apple Silicon이나 Colab T4 환경에서 새로운 모델을 시험해보기에 적합하다.

_GitHub Releases · 도구 업데이트_
