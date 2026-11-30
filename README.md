# PVF_43CP_Dashboard.zip
PVF_43CP_Dashboard.zip
43CP PVF 試塗效率與塗料品質改善成效分析系統
Streamlit Cloud / GitHub
1. Create a GitHub repository (private if necessary). Upload app.py, requirements.txt, packages.txt and .streamlit/config.toml from this folder to the repository root. Do not upload factory Excel data to GitHub.
2. In Streamlit Community Cloud, select the repository and app.py as main file, then deploy. Restrict access according to company policy before uploading confidential data.
3. Upload Excel (.xlsx or .xls), select the sheet, review Task 1 and apply corrections, set analysis periods in the sidebar and confirm them.
Local run (optional)
pip install -r requirements.txt then streamlit run app.py.
Analysis notes
- Only 43CP. Orders are classified as 一般訂單 or 多PASS訂單. PASS is not trial count.
- Unknown counts and outcomes are not assumed to be one or OK. Each KPI uses its own valid denominator. Candidate events and automatically linked continuations must be reviewed. The 180-minute linking rule is a heuristic, not a confirmed factory standard. Corrections are held in the current session; download the reviewed workbook before closing it.
- PNB/PVF keywords and trial terminology define candidates, not a validated complete production census. Other candidate records are listed for audit. Downtime is recorded downtime, not verified pure trial duration. Date periods do not establish causality.
- Word charts are recreated using matplotlib; the report truncates long tables to 35 rows; use Excel for full results. PNG download is via each Plotly chart camera icon. Statistical inference is intentionally not automated because repeated PASS observations may be dependent.
- Tested core parsing and Excel export against the supplied Merged_Data.xlsx: 42,375 input rows, 99 candidate events, 50 exact count values. This is a preliminary extraction, not validated KPI results. Streamlit UI/cloud deployment was not tested in the build environment.
