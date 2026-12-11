# PS5 台灣電商補貨監控工具

輕量級 Python 監控工具，透過台灣電商平台的商品 JSON API 檢查 PS5 庫存與價格，並在商品從「缺貨（或初次偵測）」變為「有貨」時透過 Discord Webhook 發送通知。

## 專案結構

```text
ps5-restock-monitor/
├── checkers/
│   ├── __init__.py     # 平台檢查器註冊表與工廠函式
│   ├── base.py         # 共用基底類別、JSON-LD 解析與結果資料結構
│   ├── pchome.py       # PChome 24h 庫存檢查（官方 ecapi JSON API）
│   ├── acergaming.py   # 宏碁遊戲官方線上商店庫存檢查
│   ├── sony.py         # Sony Store 台灣官網庫存檢查
│   ├── bahamut.py      # 巴哈姆特電玩商城庫存檢查
│   ├── yahoo.py        # Yahoo 奇摩購物中心庫存檢查
│   └── myfone.py       # myfone 網路門市庫存檢查
├── config.json         # 監控商品清單與請求間隔設定
├── notifier.py         # Discord Webhook 通知模組（支援模擬模式）
├── main.py             # 主程式（單次檢查入口，適合排程執行）
├── requirements.txt    # Python 相依套件
├── .env.example        # 環境變數範本
├── .env                # 本機環境變數（已列入 .gitignore）
├── state.json          # 上次檢查狀態快取（執行後自動建立，已列入 .gitignore）
└── .gitignore
```

## 支援平台

| 平台代碼 (`platform`) | 平台名稱 | 抓取方式 |
| --- | --- | --- |
| `pchome` | PChome 24h | 官方商品按鈕 JSON API |
| `acergaming` | 宏碁遊戲官方線上商店 | 輕量級 HTTP + 商品頁 `data-qty` / 價格解析 |
| `sony` | Sony Store 台灣官網 | 輕量級 HTTP + DataLayer 狀態與價格解析 |
| `bahamut` | 巴哈姆特電玩商城 | 輕量級 HTTP + Schema.org JSON-LD |
| `yahoo` | Yahoo 奇摩購物中心 | 輕量級 HTTP + Schema.org JSON-LD |
| `myfone` | myfone 網路門市 | 輕量級 HTTP + Schema.org JSON-LD |

## 快速開始

### 1. 啟用虛擬環境並安裝套件

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 設定 Discord Webhook

複製 `.env.example` 為 `.env`（若尚未建立），填入您的 Webhook URL：

```env
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/你的ID/你的TOKEN
```

> 若 `DISCORD_WEBHOOK_URL` 留空，程式會以**模擬通知模式（Dry Run）**執行，僅在終端機印出通知預覽。

### 3. 設定監控商品 (`config.json`)

每筆商品支援填入 `product_id` 或 `url`（或兩者皆填），並可選填 `max_price` 設定價格上限（僅在有貨且售價 `<= max_price` 時才會發送通知）：

```json
{
  "request_delay_seconds": 1.5,
  "products": [
    {
      "name": "SONY PS5 Slim 輕型光碟版主機 (CFI-2118A01)",
      "platform": "pchome",
      "product_id": "DGBJG9-A900JDN7K",
      "url": "https://24h.pchome.com.tw/prod/DGBJG9-A900JDN7K",
      "max_price": 20180
    }
  ]
}
```

### 4. 執行單次檢查或啟動定時排程

單次檢查：

```bash
python main.py
```

發送 Discord 測試通知：

```bash
python main.py --test-notify
```

自動定時檢查（預設每 1 分鐘的第 01 秒觸發，並將日誌同步寫入 `monitor.log`）：

```bash
python scheduler.py --interval-minutes 1 --second 1
```

固定秒數迴圈模式（例如每 30 秒檢查一次、執行 275 秒後結束，供 GitHub Actions 使用）：

```bash
python -u scheduler.py --interval-seconds 30 --duration-seconds 275 --immediate --no-file-log
```

## 狀態防洗版機制 (`state.json`)

| 上次狀態 | 本次狀態 | 是否發送通知 |
| --- | --- | --- |
| 初次偵測 | 有貨 | 是 |
| 初次偵測 | 缺貨 | 否 |
| 缺貨 | 有貨 | 是 |
| 有貨 | 有貨 | 否（避免重複洗版） |
| 有貨 | 缺貨 | 否（重設為缺貨，待下次補貨再通知） |

## 擴充其他電商平台

1. 在 `checkers/` 新增模組（例如 `checkers/momo.py`），繼承 `BaseChecker` 並實作 `check()`。
2. 在 `checkers/__init__.py` 的 `CHECKER_REGISTRY` 註冊平台名稱。
3. 在 `config.json` 中將商品的 `platform` 設為新平台名稱即可。
