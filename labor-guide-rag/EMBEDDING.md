# 임베딩 모델 변경 결정

2026-12-03: 사용자가 교육 과정에서 모델 대체 허용을 확인했다고 전달하여 EmbeddingGemma 2로 변경.

## 설정

- [공통 설정](app/public/embedding-config.json): Node·브라우저 구현 시 같은 파일을 읽는다.
- 모델: `onnx-community/embeddinggemma-2-ONNX`, 리비전 `daa72c51243991dfcaf9f9137d2c573d8f7790c0`.
- Transformers.js `4.3.2`를 사용할 계획. npm 게시 버전 확인, 설치·실행은 아직 하지 않음.
- 텍스트 전용: `AutoConfig`의 `vision_config`, `audio_config`를 null로 설정하고 `AutoModel` 로드. 모든 인코더를 로드하는 기본 feature-extraction pipeline은 피한다.
- q4 텍스트 모델과 외부 가중치 사용. 모델 카드상 약175MB는 텍스트 가중치 크기이며 토크나이저·런타임·최대 메모리를 포함한 수치가 아니다.
- 질문: `task: search result | query: {질문}`.
- 문서: `title: {section} | text: {text}`.
- 동일 리비전의 토크나이저·모델로 생성한 768차원 `sentence_embedding` 사용. 유한값·차원·L2 길이 검사 및 필요 시 L2 재정규화.
- 기존 300m의 `last_hidden_state` 수동 평균 풀링을 그대로 이식하지 않는다. 새 모델은 풀링 후 512→768 투영이 있으므로 최종 출력을 사용한다.
- Node CPU / 브라우저 WASM을 우선 검증하고 WebGPU도 비교한다. 실제 호환·속도는 미검증이므로 실행 성공으로 표현하지 않는다.
- 모델 자체 문맥은 8,192토큰이나 초기 구현에서는 입력당 2,048토큰·배치1로 제한한다. 초과 조문은 자동 절단하지 않고 재청크 대상으로 알린다. 이는 PC 부담과 WebGPU의 약2,700토큰 배치 주의사항을 고려한 초기 설정이다.

## 변경 후 검증할 것

1. 동일 한국어 문구의 Node·브라우저 벡터 코사인 >= 0.99.
2. 초기15개 청크의 벡터가 모두 유한한 768차원이며 L2 길이가 1에 가까운지 검사.
3. 모델 ID·리비전·양자화·입력 포맷·출력 방식이 다른 벡터스토어는 재사용하지 않음.
4. 자료 안·경계·밖 질문의 검색 순위와 약한 근거 경고 확인. `0.55`는 미보정 초기값이며 정답 확률이 아님.
5. WASM에서 q4가 실행되지 않거나 Node와 불일치하면 오류를 기록하고 대안 결정. q8 등으로 바꾸는 경우 문서·질문을 모두 같은 설정으로 재생성하며 다운로드 증가를 안내.
6. Node와 브라우저 구현은 공통 설정을 사용하되, 실행 환경별 설정 차이를 검증 기록에 남김.

아직 벡터를 생성하지 않았으므로 기존 벡터 재생성 비용은 발생하지 않았다. 한국어 노동법 검색 성능이 이전 모델보다 좋아졌다는 결론은 아직 내리지 않았다.

## 확인한 출처

- [ONNX 모델 카드](https://huggingface.co/onnx-community/embeddinggemma-2-ONNX): 선택적 인코더, 입력 접두어, 최종 출력, 양자화·런타임 안내 확인.
- [고정 리비전 config](https://huggingface.co/onnx-community/embeddinggemma-2-ONNX/resolve/daa72c51243991dfcaf9f9137d2c573d8f7790c0/config.json): 모델 종류·출력768·외부 가중치 설정 확인.
- Hugging Face 모델 API에서 리비전 확인, `npm.cmd view @huggingface/transformers version`에서 4.3.2 확인.
