# 🖥️ 로컬 LLM 데일리 · 12월 21일

## [llama.cpp 최신 b13559 릴리스, Quark 모델 추가](https://github.com/ggml-org/llama.cpp/releases/tag/b13559)

llama.cpp가 최근 b13559 릴리스를 통해 Quark 모델을 추가했습니다. Quark는 16개 레이어로 구성된 하이브리드 모델로, 슬라이딩 윈도우 어텐션과 게이트드 단기 컨볼루션을 결합했으며, 1M 컨텍스트 체크포인트에 YaRN을 사용합니다. 또한 OpenCL 성능 최적화와 Adreno 850 GPU 지원 개선도 포함되었습니다.

**💡 학우들에게 의미**

llama.cpp 최신 버전은 CPU와 Mac 환경에서 다양한 최적화와 새로운 모델 지원을 제공합니다. Mac Apple Silicon이나 노트북 CPU 환경에서 최신 바이너리를 받아 실행해보며 성능 변화를 체감해보는 것을 추천합니다.

_GitHub Releases · 도구 업데이트_

## [LoyalAI/loyal-6gb, 27B 파라미터 6.16GB 경량 모델 출시](https://huggingface.co/LoyalAI/loyal-6gb)

LoyalAI에서 27B 파라미터의 ternary 가중치를 사용하는 'loyal-6gb' 모델을 공개했습니다. 모델 파일 크기는 6.16GB로, 기존 16비트 모델 대비 8.7배 작아 노트북, Colab 무료 T4, Mac Apple Silicon 환경에서 실행이 가능합니다.

**📊 성능 평가**

• IFEval: **91.8** (비교: Qwen 3.8 27B(91.3), Bonsai 2.5 27B(90.8)) — 제조사 발표
• IFBench: **75.9** (비교: Qwen 3.8 27B(71.0), Bonsai 2.5 27B(71.0)) — 제조사 발표
• τ²-bench: **82.4** (비교: Qwen 3.8 27B(80.6), Bonsai 2.5 27B(82.0)) — 제조사 발표
• BFCL v3 (Tool calling): **76.2** (비교: Qwen 3.8 27B(71.2), Bonsai 2.5 27B(72.6)) — 제조사 발표

**💻 내 환경에서 돌아갈까?**

🟡 노트북 CPU 16GB: 조건부 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Colab T4: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요
🟢 Mac: 가능 — loyal-6gb(파일 6.16GB) 기준 약 7.7GB 필요

**💡 학우들에게 의미**

6.16GB 크기의 loyal-6gb 모델은 노트북 CPU 16GB 환경에서 조건부 실행 가능하며, Colab 무료 T4와 Mac Apple Silicon에서는 원활히 구동됩니다. AI 교육과정 학생이라면 이 모델을 받아 직접 실행해보고, 도구 호출과 긴 컨텍스트 처리 성능을 체험해보는 것을 추천합니다.

_Hugging Face · 새 모델_

## [Ollama v0.40.25, 로컬 실행 도구 최신 업데이트](https://github.com/ollama/ollama/releases/tag/v0.40.25)

Ollama가 v0.40.25로 업데이트되며 Mistral 5 모델 NemoChonk 양자화 지원과 headless Linux 로그인 개선 등이 추가됐다. 이번 릴리스는 로컬 LLM 실행을 더욱 쉽게 만들어준다.

**💡 학우들에게 의미**

Ollama 최신 버전은 Mistral 5 양자화 모델을 포함해 로컬 실행 환경에서 다양한 모델을 쉽게 다룰 수 있게 한다. Mac Apple Silicon이나 Colab 환경에서 직접 최신 릴리스를 설치해 사용해보길 권장한다.

_GitHub Releases · 도구 업데이트_
