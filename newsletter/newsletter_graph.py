"""기존 파일명을 사용하는 코드용 호환 진입점. 완성 코드는 newsletter.py에 있다."""

import sys

import newsletter


if __name__ == "__main__":
    newsletter.main()
else:
    # 기존 테스트/노트북의 함수 교체도 완성 모듈에 반영한다.
    sys.modules[__name__] = newsletter
