# Intervals.icu × Garmin 訓練及恢復即時儀表板（繁體中文・廣東話｜支援自攜 API Key）

嚴格**只讀（Read-Only）**雙源運動與恢復分析項目：支援每位用家**喺自己瀏覽器本機輸入及儲存個人 API Key（BYOK）**，即時讀取 **Intervals.icu** 與 **Garmin Connect Personal API** 過去一日最新訓練負荷（CTL / ATL / Form TSB）、跑步功率與每公里分段、跑姿動態、睡眠階段（深睡 / 淺睡 / REM）、HRV 個人平衡區間、Body Battery 曲線、全天候壓力同體能年齡，並以自然廣東話提供互動儀表板同教練建議。

---

## 核心特色與私隱安全保證

1. **自攜 API Key 本機儲存（BYOK）**：
   - 點擊右上角 **「API Key 設定」** 即可貼上你個人嘅只讀 API Key。
   - 採用瀏覽器 **`localStorage`**（記住喺自己部機）或 **`sessionStorage`**（只限今次分頁，閂分頁即自動清除）——比傳統 Cookie 更安全，唔會隨靜態資源自動外傳，亦提供一鍵 **「清除本機 Key」** 按鈕。
   - 當使用自攜 Key 時，後端**絕不寫檔、絕不記 Log、亦絕不將你嘅健康數據存入伺服器快取**。
2. **100% 嚴格只讀安全鎖**：
   - 底層鎖死只允許 `GET` 資料請求（以及 Garmin 官方唯一換取短期唯讀 JWT 之 `/personal-api-key/token` 端點），**絕不修改任何活動、訓練計劃、Wellness 或帳戶設定**。
3. **雙模式運作**：
   - **完整雙源模式（FastAPI / Docker 後端）**：同時直連 Intervals.icu + Garmin Connect Personal API（突破 Garmin 瀏覽器 CORS 限制，完整呈現 Body Battery 時間曲線、睡眠深／淺／REM 階段及 HRV 個人平衡帶）。
   - **純靜態無後端模式（如 GitHub Pages）**：用家喺瀏覽器填入 Intervals.icu API Key 後，可直接由瀏覽器經 CORS 向 Intervals.icu 只讀拉取最新訓練、分段、跑姿同同步咗嘅 HRV / 睡眠 / 靜息心率數據，完全唔經任何第三方伺服器！
4. **一鍵匿名分享**：右上角切換 **「匿名分享」**（或網址加 `?anon=1`），即時隱藏姓名、實際年齡同活動地點名稱，方便截圖或分享俾教練／跑友。

---

## 快速開始（用家無需改 Code，開網頁即用）

### 方式 1：Docker / 本機啟動（支援完整 Intervals.icu + Garmin 雙源直連）

無需預先喺伺服器填任何 `.env` 密鑰，直接啟動後打開網頁，每位用家各自喺瀏覽器右上角 **「API Key 設定」** 輸入自己條 Key 即可：

```bash
# Python 直接啟動（Python 3.12+）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

或使用 Docker（亦可一鍵部署上 Render / Fly.io / Railway / Cloud Run 俾跑友一齊用各自嘅 Key）：

```bash
docker build -t intervals-garmin-dashboard .
docker run --rm -p 8000:8000 intervals-garmin-dashboard
```

> *進階（個人自用免填）：如果你係自己一個人自架，亦可以 `cp .env.example .env` 填入預設環境變數 Key，並可選配 `DASHBOARD_ACCESS_TOKEN` 通行碼保護。*

### 方式 2：GitHub Pages 模式（支援 AES-256-GCM 密碼加密雙源同步 或 純前端 BYOK）

Repo 內置 [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml)（預設每日香港時間 09:00、12:00、23:00 自動執行），喺 GitHub Repo **Settings → Pages → Source** 揀 **GitHub Actions** 即可部署：

- **私密雙源加密模式（推薦個人自用，突破 Garmin CORS 且街外人零數據可見）**：
  喺 Repo **Settings → Secrets and variables → Actions** 新增三個 Secrets：
  - `INTERVALS_ICU_API_KEY`
  - `GARMIN_PERSONAL_API_KEY`
  - `DASHBOARD_PASSWORD`（你自己設定嘅解鎖密碼）
  GitHub Actions 後台拉齊 Intervals.icu + Garmin Body Battery / 睡眠階段數據後，會以 **AES-256-GCM（PBKDF2 600,000 次迭代）** 加密成密文先發佈上 GitHub Pages。街外人打開網頁或下載 `data.json` 只會見到密文亂碼；只有你喺自己瀏覽器輸入密碼，先會透過瀏覽器原生 Web Crypto API 本機解密顯示。
- **純前端 BYOK 模式**：若唔設定任何 GitHub Secrets，任何用家打開網頁後可喺右上角輸入自己嘅 **Intervals.icu API Key**，由瀏覽器直接向 Intervals.icu 拉取最新只讀數據並儲存 Key 喺自己部機。

---

## 點樣拎個人只讀 API Key？

- **Intervals.icu API Key**：登入 Intervals.icu 網頁版 → **Settings → Developer Settings → API Key**（系統自動以 Athlete ID `0` 讀取你本人帳戶）。
- **Garmin Connect Personal API Key**：登入 Garmin Connect 網頁版 → **Settings → Account → Personal API Token → Create Key**（官方個人只讀 Key）。

---

## 專案結構

```text
intervals-garmin-dashboard/
├── .github/workflows/deploy-pages.yml  # 自動部署 BYOK 網頁至 GitHub Pages
├── app/
│   ├── clients.py                      # 嚴格只讀 Intervals.icu & Garmin Personal API 客戶端
│   ├── analyzer.py                     # 雙源數據校準、匿名脫敏、廣東話動態教練分析
│   ├── main.py                         # FastAPI 即時伺服器（支援 BYOK Header 零落盤模式）
│   └── static/
│       ├── index.html                  # 儀表板介面 + 本機 API Key 設定對話框
│       ├── styles.css                  # Vanilla CSS 深／淺色運動數據設計系統
│       └── app.js                      # 本機 localStorage/sessionStorage 管理 + CORS 直連 + SVG 圖表
├── scripts/
│   └── build_static.py                 # 可選：匯出單檔離線 HTML 分享工具
├── tests/
│   └── test_dashboard.py               # 只讀安全鎖、BYOK Header 隔離與匿名脫敏單元測試
├── .env.example
├── Dockerfile
└── requirements.txt
```
