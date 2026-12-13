# World price list

주가지수, 개별주식, 원자재, 암호화폐 가격을 15분마다 자동으로 모아 GitHub Pages로 보여 줍니다.

- 자산 목록: `assets.json` (한 줄에 자산 하나)
- 수집: `fetch.py` (Yahoo Finance, CoinGecko) → `data.json`
- 자동 실행: `.github/workflows/update.yml` (15분마다, Claude 토큰 사용 없음)
