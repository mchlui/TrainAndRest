# Intervals.icu × Garmin 訓練及恢復即時儀表板（繁體中文・廣東話）

嚴格**只讀（Read-Only）**雙源運動與恢復分析項目：透過 **Intervals.icu Personal API** 同 **Garmin Connect Personal API** 即時讀取過去一日最新訓練負荷（CTL / ATL / Form TSB）、跑步功率與每公里分段、跑姿動態、睡眠階段（深睡 / 淺睡 / REM）、HRV 個人平衡區間、Body Battery 曲線、全天候壓力同體能年齡，並以自然廣東話提供互動儀表板同教練建議。

## 安全與私隱保證

- **100% 嚴格只讀**：程式底層鎖死只允許 `GET` 資料請求（以及 Garmin 官方唯一換取短期唯讀 Bearer JWT 之 `/personal-api-key/token` 端點），**絕不修改任何活動、訓練計劃、Wellness 或帳戶設定**。
- **零密鑰外洩**：所有 API Key 均由伺服器環境變數或 GitHub Secrets 讀取，絕不寫入前端 HTML/JS 或 Git 紀錄；Garmin 短期 JWT 只存於後端記憶體，唔落地寫檔。
- **分享友善**：內置一鍵**「匿名分享」**開關（或網址加 `?anon=1`），即時隱藏運動員姓名、實際年齡同活動地點名稱；亦支援設定 `DASHBOARD_ACCESS_TOKEN` 通行碼保護。

---

## 兩種部署及分享方式

### 方式 A：即時直連 API 伺服器（開網頁／撳掣即刻拉最新 API）

適合本機運行、自架 NAS / VPS，或一鍵部署去 **Render / Railway / Fly.io / Google Cloud Run**（附 `Dockerfile`）：

```bash
# 1. 複製環境變數範本並填入你嘅 API Key
cp .env.example .env

# 2. 安裝依賴（Python 3.12+）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. 啟動即時 API 儀表板伺服器
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

打開 `http://localhost:8000` 即可睇到最新數據，隨時喺右上角撳 **「即時刷新 API」** 重新直連 Intervals.icu 同 Garmin 拉最新同步紀錄。

#### Docker 一鍵啟動

```bash
docker build -t intervals-garmin-dashboard .
docker run --rm -p 8000:8000 --env-file .env intervals-garmin-dashboard
```

---

### 方式 B：免伺服器 GitHub Actions + GitHub Pages（免費公開／分享連結）

唔想租／管伺服器嘅話，本 repo 已內置 [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml)：

1. 去 GitHub Repo → **Settings → Secrets and variables → Actions → New repository secret**，新增：
   - `INTERVALS_ICU_API_KEY`：Intervals.icu `Settings → Developer Settings` 內嘅 API Key
   - `GARMIN_PERSONAL_API_KEY`：Garmin Connect Web `Settings → Account → Personal API Token` 建立嘅只讀 Key
2. 去 **Settings → Pages**，喺 **Build and deployment → Source** 揀 **GitHub Actions**。
3. 去 **Actions → Refresh & Deploy Cantonese Dashboard to GitHub Pages** 撳 **Run workflow**，幾十秒就會自動經 API 拉最新數據並發布成條分享網址（預設開啟匿名保護 `DEFAULT_ANONYMOUS=true`，亦可每日早晚定時更新或隨時手動一鍵刷新）。

---

### 匯出單檔離線 HTML（方便 WhatsApp / Signal / Email 直接傳俾教練或跑友）

```bash
python3 scripts/build_static.py --out dist --anon --single-file
```

執行後 `dist/index.html` 會將樣式、互動圖表同最新數據打包成**單一離線檔案**（唔含任何 API Key），對方用手機或電腦瀏覽器直接打開就睇到完整互動分頁。

---

## 專案結構

```text
intervals-garmin-dashboard/
├── .github/workflows/deploy-pages.yml  # GitHub Pages 自動／手動刷新工作流
├── app/
│   ├── clients.py                      # 嚴格只讀 Intervals.icu & Garmin Personal API 客戶端
│   ├── analyzer.py                     # 雙源數據校準、匿名脫敏、廣東話動態教練分析
│   ├── main.py                         # FastAPI 即時 API 伺服器（含快取與通行碼保護）
│   └── static/
│       ├── index.html                  # 響應式語義化儀表板頁面
│       ├── styles.css                  # Vanilla CSS 深／淺色運動數據設計系統
│       └── app.js                      # 即時刷新、匿名切換及 SVG 互動圖表引擎
├── scripts/
│   └── build_static.py                 # 靜態網站／單檔離線 HTML 匯出工具
├── tests/
│   └── test_dashboard.py               # 只讀安全鎖與數據轉換單元測試
├── .env.example
├── Dockerfile
└── requirements.txt
```
