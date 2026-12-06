# Web PCW SCADA

研究用監控介面與每分鐘推論程式。偏移偵測與趨勢預測各自使用壓力中位數。
實驗以相同的 16 支壓力傳送器執行 96 次偏移與 64 次趨勢模擬。

## 實驗重現

    python3 -m pip install -r requirements.txt
    PYTHONPATH=system/backend python3 -m unittest discover -s system/backend/tests
    python3 experiments/run_chapter4.py
    python3 experiments/analyze_chapter4.py
    python3 export_scada_experiment_archive.py scada/public/experiment-archive.json evidence/forecast60_validation/paired64/minutes.csv

## Web SCADA

    cd scada
    npm ci
    npm run build
    npm run preview

由 /experiment-archive 查閱 64 次趨勢模擬。頁面以整分鐘顯示預估剩餘時間，
原始資料保留計算精度。Vercel 專案根目錄設定為 scada。
若要連線到獨立執行的 Python 後端，依部署環境設定 VITE_API_REST_URL、
VITE_API_WS_URL 及 VITE_USE_MOCK。模擬結果的證據位於 evidence/forecast60_validation。
