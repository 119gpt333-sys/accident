# 사고상황보고서 HWPX 생성 도구

화재·구조·구급·기타 사고상황보고서를 웹에서 입력하고, 원본 HWPX 양식의 표/틀/사진 프레임을 유지한 채 HWPX 파일을 생성하는 FastAPI 앱입니다.

## 주요 기능

- 탭 기반 사고상황보고서 입력 UI
- 원본 HWPX 템플릿 기반 보고서 생성
- 시간대별 조치사항 사진 OCR 불러오기
- 관련자료/현장사진 설명 입력
- 개인정보 없는 무작위 예시 생성
- `/health` 버전 확인

## 로컬 실행

```bash
uv run --with fastapi --with uvicorn uvicorn app:app --host 0.0.0.0 --port 8766
```

접속:

```text
http://127.0.0.1:8766/
```

주의: `index.html`을 더블클릭한 `file:///` 방식으로 열면 HWPX 생성/OCR 서버 기능이 동작하지 않습니다.

## Vercel 배포 메모

- Vercel에서는 생성 파일이 `/tmp/accident-report-html-output`에 임시 저장됩니다.
- 서버리스 `/tmp` 저장소는 영구 보관용이 아닙니다.
- 사진 OCR 기능을 사용하려면 Vercel 프로젝트 환경변수에 `OPENAI_API_KEY`를 설정해야 합니다.
- 공식/민감 양식이 포함될 수 있으므로 GitHub 저장소는 private 권장입니다.
