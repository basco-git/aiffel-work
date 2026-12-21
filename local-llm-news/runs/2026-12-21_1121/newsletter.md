# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [llama.cpp 최신 b13559, CPU·Mac 지원 강화](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 b13559 릴리스에서 Quark 모델을 추가하며 CPU와 Mac 환경에서의 실행 기반을 강화했습니다. OpenCL 성능 최적화와 다양한 플랫폼용 바이너리도 함께 제공되어 노트북과 Mac 사용자에게 유용합니다.

**💡 학우들에게 의미**

최신 llama.cpp 릴리스를 통해 CPU와 Mac 환경에서 다양한 모델을 실행할 수 있으니, 자신의 환경에 맞는 바이너리를 받아 직접 실행해보는 것을 추천합니다.

_GitHub Releases · 도구 업데이트_

## [LoyalAI/loyal-6gb, 27B 파라미터 6.2GB 용량 모델 출시](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI에서 26.9B 파라미터의 ternary 가중치 기반 로컬 AI 모델 loyal-6gb를 6.16GB 용량으로 공개했다. 기존 16비트 모델 대비 8.7배 용량이 작아 노트북과 Colab 환경에서 실행 가능하며, 다양한 벤치마크에서 우수한 성능을 보인다.

**📊 성능 평가**

• IFEval (Instruction following): **91.8** (비교: Qwen 3.8 27B) — Artificial Analysis
• IFBench (Instruction following new rules): **75.9** (비교: Qwen 3.8 27B) — Artificial Analysis
• τ²-bench (Solving user problems): **82.4** (비교: Qwen 3.8 27B) — Artificial Analysis
• BFCL v3 (Tool calling): **76.2** (비교: Qwen 3.8 27B) — Artificial Analysis

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — 26.9B 파라미터, 6.16GB 파일 크기
🟡 Colab T4: 조건부 — 26.9B 파라미터, 6.16GB 파일 크기
🟡 Mac: 조건부 — 26.9B 파라미터, 6.16GB 파일 크기

**💡 학우들에게 의미**

26.9B 대형 모델을 6GB 용량으로 압축해 노트북과 Colab 무료 T4에서 실험해볼 수 있으니, 환경에 맞춰 설치 후 도구 호출 기능을 활용해보자.

_Hugging Face · 새 모델_

## [Ai2 molmoweb2, 2B~27B 웹 자동화 에이전트 공개](https://ollama.com/library/molmoweb2)

Allen Institute for AI(Ai2)가 molmoweb2라는 웹 자동화용 오픈 에이전트 4종(2B, 4B, 9B, 27B)을 공개했다. 각 모델은 웹사이트 스크린샷을 읽어 작업을 수행하며, Ollama에서 로컬 실행 가능하다. 27B 모델은 유해 요청 95.5%를 거부하는 안전 기능도 갖췄다.

**📊 성능 평가**

• MolmoWeb2 2B: **45.1%** — 제조사 발표
• MolmoWeb2 4B: **60.3%** — 제조사 발표
• MolmoWeb2 9B: **66.8%** — 제조사 발표
• MolmoWeb2 27B: **75.3%** — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — 2B~9B 모델은 2.0GB~9.8GB, 27B는 18GB~23GB 파일 크기 기준
🟢 Colab T4: 가능 — 14B 이하 모델은 15GB VRAM 내 실행 가능, 9B 모델 6.6GB~9.8GB 파일 크기
🟡 Mac: 조건부 — 14B 이하 가능, 27B(18GB~23GB)는 32GB Mac에서 조건부 실행 가능

**💡 학우들에게 의미**

노트북 CPU 16GB 환경에서는 9B 이하 모델을, Colab 무료 T4와 Mac Apple Silicon에서는 27B 모델도 시도해볼 수 있다. Ollama와 Ai2 공식 확장으로 웹 자동화 실습을 시작해보자.

_Ollama · 새 모델_

## [Ollama v0.40.25, Mistral 5·Muse-Glimmer 추가](https://github.com/ollama/ollama/releases/tag/v0.40.25)

Ollama가 v0.40.25로 업데이트되며 Mistral 5(NemoChonk)와 Muse-Glimmer-1.5 모델을 지원합니다. headless Linux 로그인 편의성 개선과 llama.cpp 버전 업도 포함됐습니다.

**💡 학우들에게 의미**

Ollama 최신 버전은 새로운 모델 지원과 편의성 개선을 포함해 로컬 LLM 실험에 적합합니다. Mac이나 Colab 환경에서 최신 Ollama를 설치해 다양한 모델을 시험해보세요.

_GitHub Releases · 도구 업데이트_
