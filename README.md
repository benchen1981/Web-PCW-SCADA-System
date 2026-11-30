# Web PCW SCADA 與論文最終版

這份專案包含 Web SCADA 原始碼、推論與測試、正式及補充實驗、XeLaTeX 論文與口試交付檔。論文第一至第五章為 47 頁。

## 實驗與測試

從專案根目錄執行：

```sh
python3 experiments/run_baseline_benchmark.py
(cd evidence/balanced_32_replay && shasum -a 256 -c SHA256SUMS.txt)
python3 experiments/check_warning_time_candidate.py
PYTHONPATH=system/backend python3 -m unittest discover -s system/backend/tests
```

正式實驗為 32 支壓力傳送器乘以四組實驗，共 128 次。另批補充實驗比較最短估計時間 5 與 4 分鐘，正式參數維持 5 分鐘。正式資料通過三份 CSV 的 SHA-256 核對，22 項測試通過。

## Web SCADA

```sh
python3 export_scada_experiment_archive.py scada/public/experiment-archive.json
cd scada
npm ci
VITE_EXPERIMENT_ARCHIVE=true npm run build -- --configLoader runner
```

Pillow 可用於執行 `python3 produce_evidence.py` 重建實驗圖表。圖說引用的 SCADA 擷取紀錄隨最終圖表保留，資料來自測試環境。

## 論文與口試

以 XeLaTeX 編譯根目錄的 `main.tex` 三次，以更新目錄及交互參照。參考文獻由 `references.tex` 集中維護。已填 F2-59 審核頁由編譯載入，簽名與口試日留待口試後補登。正式文件取得後可覆蓋 `picture/approval-f2-59.pdf` 與 `picture/authorization-signed.pdf`。排版基於 NCHU 論文範本 https://github.com/dses50117/NCHU-thesis-template 。

`deliverables/` 收錄 PDF、可編輯 DOCX、Overleaf 上傳 ZIP、20 分鐘口試簡報及講稿、10 分鐘問答準備。完整下載包根目錄的 `SHA256SUMS.txt` 可驗證所有收錄檔案。

## 在本機執行整合版

先按上方步驟建置 SCADA。使用 Python 3.11 或 3.12，在專案根目錄執行：

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r system/backend/requirements.txt
PYTHONPATH=system/backend python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

開啟 `http://127.0.0.1:8000/`。服務使用本機模擬器；資料庫預設存於 `system/backend/data/`，Modbus TCP 預設監聽本機 15020。可用 `PCW_DB_PATH`、`PCW_MODBUS_HOST`、`PCW_MODBUS_PORT` 設定。若前端與後端分開啟動，可用 `PCW_CORS_ORIGINS` 指定逗號分隔的允許來源。

Vercel 的 Root Directory 設為 `scada`。公開網站使用本機模擬資料；`/experiment-archive` 提供正式受控模擬回放。工廠 PLC 接入與現場唯讀影子驗證仍須依工廠環境完成。
