# 에어득템 항공 API 연결

## 추천: 마이리얼트립 마케팅 파트너 (1순위)
한국 출발 노선, 원화 가격, 항공 최저가 캘린더 API, 수수료 최대 7~10%, 클릭 후 7일 인정.
1. partner.myrealtrip.com 에서 마케팅 파트너 가입 (개인 가능, 신분증·본인 명의 통장 사본, 검토 1~3일)
2. 승인 후 개발자센터 docs.myrealtrip.com 에서 API 키 발급
3. GitHub 저장소 doowoki1/air-deuktem → Settings → Secrets and variables → Actions → New repository secret
   - 이름: MYREALTRIP_API_KEY / 값: 발급받은 키 (채팅에 붙여넣지 말 것)
4. Actions 탭 → "항공 운임 수집" → Run workflow 로 첫 수집 확인
5. 응답 구조를 확인해 collect_flights.py의 변환 부분(TODO)을 완성

## 대안: Travelpayouts (Aviasales)
가입 즉시 토큰 발급, 승인 없음. 단 가격은 최근 48시간 검색 캐시라 실제와 다를 수 있음.
1. travelpayouts.com 가입 → Aviasales 프로그램 연결
2. Profile → API token 복사, marker(제휴 ID) 확인
3. Secrets에 TRAVELPAYOUTS_TOKEN, TRAVELPAYOUTS_MARKER 등록

## 구조
GitHub Actions(6시간마다)가 수집 → data/flights.json 커밋 → 정적 페이지가 JSON을 읽어 표시.
API 키는 Secrets에만 있고 페이지 코드에 노출되지 않음.
