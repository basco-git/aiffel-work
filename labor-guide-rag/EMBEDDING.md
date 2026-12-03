# 임베딩 모델 변경 결정

2026-12-03: 사용자가 교육 과정에서 모델 대체 허용을 확인했다고 전달하여 EmbeddingGemma 2로 변경.

## 설정

- [공통 설정](app/public/embedding-config.json): Node·브라우저 구현 시 같은 파일을 읽는다.
- 모델: `onnx-community/embeddinggemma-2-ONNX`, 리비전 `daa72c51243991dfcaf9f9137d2c573d8f7790c0`.
- Transformers.js `4.3.2`를 사용할 계획. npm 게시 버전 확인, 설치·실행은 아직 하지 않음.
- 텍스트 전용: `AutoConfig`의 `vision_config`, `audio_config`를 null로 설정하고 `AutoModel` 로드. 모든 인코더를 로드하는 기본 feature-extraction pipeline은 피한다.
- **q8(`model_quantized`) 텍스트 모델과 외부 가중치 사용.** 가중치 약314MB(313,724,928바이트), 토크나이저·런타임·최대 메모리는 별도. (초기 계획은 q4 175MB였으나 아래 「WASM 불가 발견」 이후 q8로 변경: 문서 벡터를 q8로 재생성했다.)
- 질문: `task: search result | query: {질문}`.
- 문서: `title: {section} | text: {text}`.
- 동일 리비전의 토크나이저·모델로 생성한 768차원 `sentence_embedding` 사용. 유한값·차원·L2 길이 검사 및 필요 시 L2 재정규화.
- 기존 300m의 `last_hidden_state` 수동 평균 풀링을 그대로 이식하지 않는다. 새 모델은 풀링 후 512→768 투영이 있으므로 최종 출력을 사용한다.
- 문서 임베딩: Node CPU. 질문 임베딩: **브라우저 WebGPU 필수**(WASM 불가, 아래 참조).
- 모델 자체 문맥은 8,192토큰이나 초기 구현에서는 입력당 2,048토큰·배치1로 제한한다. 초과 조문은 자동 절단하지 않고 재청크 대상으로 알린다. 이는 PC 부담과 WebGPU의 약2,700토큰 배치 주의사항을 고려한 초기 설정이다.

## 변경 후 검증할 것

1. 동일 한국어 문구의 Node·브라우저 벡터 코사인 >= 0.99.
2. 초기15개 청크의 벡터가 모두 유한한 768차원이며 L2 길이가 1에 가까운지 검사.
3. 모델 ID·리비전·양자화·입력 포맷·출력 방식이 다른 벡터스토어는 재사용하지 않음.
4. 자료 안·경계·밖 질문의 검색 순위와 약한 근거 경고 확인. `0.55`는 미보정 초기값이며 정답 확률이 아님.
5. (결과 반영됨) 아래 「WASM 불가 발견」 참조.

## WASM 불가 발견과 대응 (2026-12-03, 실측)

1. 브라우저 WASM에서 q4가 세션 생성에 실패했다: `Could not find an implementation for GatherBlockQuantized(1) node ... /model/embed_tokens/Gather_Quant`. Node CPU에서는 같은 파일이 동작해 Node 검증만으로는 드러나지 않았다.
2. 고정 리비전의 ONNX 그래프 파일을 직접 검사한 결과(연산 이름 문자열 탐색):

| 변형 | GatherBlockQuantized | 가중치 크기 |
|---|---|---|
| q4 / q4f16 / q8(`model_quantized`) | 있음 | 175 / 157 / 314MB |
| fp16 / fp32 | 없음 | 542MB / 1.08GB |

3. 따라서 q8로 바꿔도 WASM 문제는 해결되지 않았다(q8 WASM도 같은 오류로 재확인). 처음 "q8이면 해결"이라 본 가설은 틀렸다. WASM에서 쓸 수 있는 fp16·fp32는 용량이 너무 커서 채택하지 않았다.
4. 모델 카드가 권장하는 **WebGPU**로 실행해 성공했다(Chrome 자동화 환경, 어댑터 존재 확인): 질문 1개 검색 완료, 상위5개 순위가 Node q8과 동일, Node↔브라우저 질문 벡터 코사인 0.9999999994(기준 0.99). 약78초(첫 다운로드 포함).
5. 결정: **q8 유지 + WebGPU 필수.** q4로 되돌리면 재임베딩·재검증이 다시 필요하고 모델 카드상 q4의 fp32 대비 유사도가 더 낮다(text 0.988 vs q8 0.9997). 앱은 WASM 선택지를 제거하고, WebGPU가 없으면 이유를 설명하는 오류를 표시한다.
6. 한계: WebGPU 지원 브라우저·GPU가 필요하다. 이 PC의 Chrome에서만 확인했으며 다른 사용자 기기·모바일·WebGPU 미지원 환경에서는 앱이 검색을 수행하지 못한다. 배포 전 다른 기기에서 확인하거나 지원 환경을 README에 명시해야 한다.
6. Node와 브라우저 구현은 공통 설정을 사용하되, 실행 환경별 설정 차이를 검증 기록에 남김.

아직 벡터를 생성하지 않았으므로 기존 벡터 재생성 비용은 발생하지 않았다. 한국어 노동법 검색 성능이 이전 모델보다 좋아졌다는 결론은 아직 내리지 않았다.

## 확인한 출처

- [ONNX 모델 카드](https://huggingface.co/onnx-community/embeddinggemma-2-ONNX): 선택적 인코더, 입력 접두어, 최종 출력, 양자화·런타임 안내 확인.
- [고정 리비전 config](https://huggingface.co/onnx-community/embeddinggemma-2-ONNX/resolve/daa72c51243991dfcaf9f9137d2c573d8f7790c0/config.json): 모델 종류·출력768·외부 가중치 설정 확인.
- Hugging Face 모델 API에서 리비전 확인, `npm.cmd view @huggingface/transformers version`에서 4.3.2 확인.
