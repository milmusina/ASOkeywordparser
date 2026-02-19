# ASO Keyword Spy Tool

Streamlit app to analyze App Store and Google Play top apps, extract keyword trends, and track competitor collections.

## Features
- Top charts analysis for App Store and Google Play
- Keyword frequency extraction with stop-word filtering
- Google Play description inclusion (optional)
- History tracking in `aso_history.csv`
- Competitor collection mode (IDs list + CSV import/export)
- Clean, light UI theme

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run
```bash
streamlit run app.py
```

## Notes
- App Store data uses Apple RSS / iTunes RSS / iTunes Search as fallbacks.
- Google Play data uses the available `google_play_scraper` API in your installed version.

## Deploy (Streamlit Community Cloud)
1. Push this repo to GitHub.
2. Go to https://share.streamlit.io and connect your GitHub.
3. Select this repo and set the main file to `app.py`.
4. Deploy.
