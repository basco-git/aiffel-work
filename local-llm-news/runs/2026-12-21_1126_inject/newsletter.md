# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [llama.cpp 최신 b13559: Quark 모델 추가 및 최적화](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최신 b13559 버전에서 Quark 모델을 추가했습니다. Quark는 16개 층의 하이브리드 구조로, 슬라이딩 윈도우 어텐션과 게이트 단기 합성곱을 결합하며, 1M 컨텍스트 체크포인트에 YaRN을 사용합니다. 또한 OpenCL 성능 최적화와 Adreno 850 GPU 지원 개선도 포함되었습니다.

**💡 학우들에게 의미**

CPU와 Mac Apple Silicon 환경에서 llama.cpp 최신 버전을 사용해 Quark 모델을 시험해보세요. 특히 Mac ARM64용 바이너리가 제공되어 Apple Silicon 사용자에게 적합합니다.

_GitHub Releases · 도구 업데이트_

## [LoyalAI/loyal-6gb, 27B 파라미터 6.16GB 경량 모델 출시](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI가 27B 파라미터의 ternary 가중치 기반 경량 모델 loyal-6gb를 공개했다. 모델 파일 크기는 6.16GB로, Colab 무료 T4와 Mac Apple Silicon에서 원활히 실행 가능하며 노트북 CPU 16GB 환경에서는 조건부로 실행할 수 있다.

**📊 성능 평가**

• IFEval: **91.8** (비교: Qwen 3.8 27B, Bonsai 2.5 27B) — 제조사 발표
• IFBench: **75.9** (비교: Qwen 3.8 27B, Bonsai 2.5 27B) — 제조사 발표
• τ²-bench: **82.4** (비교: Qwen 3.8 27B, Bonsai 2.5 27B) — 제조사 발표
• BFCL v3: **76.2** (비교: Qwen 3.8 27B, Bonsai 2.5 27B) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Colab T4: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Mac: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요

**💡 학우들에게 의미**

Colab T4와 Mac Apple Silicon 사용자는 loyal-6gb 모델을 바로 받아 실행해보고, 노트북 CPU 16GB 사용자는 조건부로 시도해보는 것을 추천한다. 6.16GB 파일 크기로 로컬에서 개인 비서용 AI를 경험하기 적합하다.

_Hugging Face · 새 모델_

## [Ai2 molmoweb2, 웹 자동화 4개 크기 공개](https://ollama.com/library/molmoweb2)

Ai2가 웹 작업 자동화용 오픈 브라우저 에이전트 molmoweb2를 2B부터 27B까지 4가지 크기로 공개했다. 각 모델은 웹사이트 내 스크린샷을 읽고 클릭, 폼 작성, 질문 응답을 수행하며, Ollama와 공식 크롬 확장으로 로컬 실행 가능하다.

**📊 성능 평가**

• Online-Mind2Web task success MolmoWeb2 2B: **45.1%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 4B: **60.3%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 9B: **66.8%** — 제조사 발표
• Online-Mind2Web task success MolmoWeb2 27B: **75.3%** — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟢 노트북 CPU 16GB: 가능 — 4B(파일 4.4GB) 기준 약 5.9GB 필요
🟢 Colab T4: 가능 — 4B(파일 4.4GB) 기준 약 5.9GB 필요
🟢 Mac: 가능 — 4B(파일 4.4GB) 기준 약 5.9GB 필요

**💡 학우들에게 의미**

노트북 CPU 16GB, Colab 무료 T4, Mac Apple Silicon 모두 4B 모델(파일 크기 4.4GB)까지 무리 없이 실행 가능하다. 웹 자동화 실습을 위해 4B 또는 9B 모델을 받아 써보길 권장한다.

_Ollama · 새 모델_

## [뮤즈 글리머 1.5, 속도 빠른 로컬 LLM](https://arca.live/b/alpaca/192858114)

뮤즈 글리머 1.5 모델은 빠른 속도로 주목받고 있으며, 복잡한 작업에 대한 성능은 아직 평가 중입니다. 사용자 후기에서는 QFN, QWEN4보다 작업 완료 속도가 더 빠르다는 의견도 있습니다.

**💡 학우들에게 의미**

로컬 환경에서 빠른 응답 속도를 원하는 학생이라면 뮤즈 글리머 1.5를 시도해보는 것이 좋습니다. 특히 노트북 CPU나 Colab T4 환경에서 가볍게 테스트해볼 만합니다.

_아카라이브 로컬 채널 · 도구 업데이트_
