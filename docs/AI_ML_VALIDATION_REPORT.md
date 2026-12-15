# KKH-25 AI & ML Validation Report

| Model / Pipeline | Status | Honest Assessment |
| :--- | :--- | :--- |
| **Security Sentinel (`IsolationForest Joblib`)** | **FIXED AND TESTED** | Trained on 156 inspection rows (`F1: 0.8857`, `Recall: 1.0` on synthetic spoof benchmark). Advisory review flags only (`FLAGGED_SPOOF`). |
| **YOLO26n (`yolo26n.pt` / `yolo26n.onnx`)** | **BLOCKED BY EXTERNAL DEPENDENCIES OR MISSING DATA** | Weights & ONNX exported (`9.4 MB`), but `torch-2.15.0+cu132` on Windows exits silently at epoch 1 and `taroii/pothole-detection` lacks ground-truth multi-class bounding boxes. |
| **Monsoon Risk Ensemble (`CatBoost + LightGBM + SHAP`)** | **BLOCKED BY EXTERNAL DEPENDENCIES OR MISSING DATA** | Native DLL/import crash in `dgpu-core` Python 3.13 when importing `optuna/catboost/lightgbm/shap`; runtime honestly reports `MODEL_NOT_TRAINED`. |
| **Tamil Voice Intelligence** | **IMPLEMENTED BUT NOT FULLY VERIFIED** | Sovereign Tamil defect lexicon parser verified (`100%` entity extraction on 4 eval prompts); external Bhashini/Groq ASR unconfigured (`UNCONFIGURED`). |
