# Drishya AI Labs: Enhancing Alarm Intelligence Through Machine Learning

This project demonstrates an end-to-end alarm intelligence workflow. It includes the original synthetic demo and a reproducible training route for the supplied IM009B industrial-alarm workbook.

## Project structure

- `data/` – synthetic alarm dataset and data-generation script
- `notebooks/` – pipeline scripts and reproducible notebook
  - `01_data_cleaning.py` – load raw data, clean, and export
  - `02_eda.py` – exploratory data analysis with static charts
  - `03_feature_engineering.py` – temporal and risk feature extraction
  - `04_model_training.py` – train Random Forest and save model
  - `05_model_evaluation.py` – evaluate saved model and generate confusion matrix
  - `06_alarm_intelligence.py` – composite alarm intelligence scoring
  - `09_sagd_alarm_intelligence_pipeline.py` – full SAGD analytics, CHB chattering models, and Markov chain runner
  - `SAGD_Alarm_Intelligence_Analysis.ipynb` – executed reproducible analysis notebook with inline charts
- `src/` – reusable ML logic (`sagd_data.py`, `sagd_descriptive.py`, `sagd_chattering.py`, `sagd_markov.py`, `alarm_pipeline.py`)
- `app/` – Streamlit interactive dashboards (`sagd_dashboard.py` for the full SAGD suite, `external_app.py`, `app.py`)
- `models/` – trained model artifacts (`chattering_*.joblib`, `best_model.joblib`)
- `reports/` – generated metrics (`sagd_alarm_intelligence_summary.json`), CSV tables (`sagd_tables/`), and charts (`sagd_charts/`)
- `tests/` – automated pipeline verification (`test_sagd_pipeline.py`)
- `dashboard/` – static visualization helper
- `services/` – independently deployable severity, alarm-type, sequence, and gateway services
- `docs/system-design.md` – service boundaries, contracts, data controls, and deployment design

## Quick start

> **Case Data Notice:** The IIM Bangalore case PDF and Excel workbook (`IM009B-XLS-ENG.xlsx`) are excluded from version control due to copyright. Place your authorized academic copy at `data/IM009B-XLS-ENG.xlsx` before re-running training scripts.

1. Create a virtual environment and install dependencies:

```bash
pip install -r requirements.txt
```

2. Run the full SAGD Alarm Intelligence pipeline (Task 1 Descriptive + ISA 18.2 Floods, Task 2 CHB Chattering Models, Task 3 Markov Chain):

```bash
python notebooks/09_sagd_alarm_intelligence_pipeline.py
python -m unittest discover -s tests -p "test_sagd_pipeline.py" -v
```

3. Launch the interactive SAGD Alarm Intelligence dashboard:

```bash
streamlit run app/sagd_dashboard.py
```

4. (Legacy / alternative pipelines) Train the original synthetic demo or earlier workbook models:

```bash
python data/generate_alarm_data.py
python notebooks/04_model_training.py
python notebooks/07_external_dataset_training.py
python notebooks/08_supporting_model_training.py
streamlit run app/external_app.py
```

6. Run the services through the API gateway:

```bash
docker compose up --build
```

The gateway is available at `http://localhost:8080`; all endpoints use the
`/v1/` namespace. See [system-design.md](docs/system-design.md) for contracts
and service ownership.

7. (Optional) Run the original synthetic demo pipeline:

```bash
python notebooks/01_data_cleaning.py
python notebooks/02_eda.py
python notebooks/03_feature_engineering.py
python notebooks/05_model_evaluation.py
python notebooks/06_alarm_intelligence.py
```

8. Launch the original synthetic demo dashboard:

```bash
streamlit run app/app.py
```

## Dashboard features

The interactive Streamlit dashboard includes:

- **Hero section** with animated severity signal orbs and a floating particle background
- **KPI metric cards** with glassmorphism effects and staggered entry animations
- **Overview tab** – alarm trend charts, severity donut, location hotspot bars, temporal heatmap (hour × day), alarm type breakdown, and recent events table
- **3D Explorer tab** – rotatable, animated 3D scatter plot of duration × response × frequency across months
- **Model Insights tab** – feature importance chart, confusion matrix heatmap, per-class precision/recall/F1, Alarm Intelligence Score distribution, and feature correlation matrix
- **Predict tab** – interactive form for single-alarm severity prediction with model confidence visualization
- **About tab** – project methodology, ML pipeline workflow, dataset schema, technology stack, and key features

## Project flow

1. Generate a realistic synthetic alarm dataset (5,000 records)
2. Clean and validate the raw data
3. Perform exploratory data analysis
4. Engineer features for severity prediction (13 features including temporal, recurrence, and categorical)
5. Train a Random Forest Classifier (300 estimators, balanced class weighting)
6. Evaluate model performance (accuracy, confusion matrix, per-class metrics)
7. Compute Alarm Intelligence Scores for risk prioritization
8. Deploy an interactive prediction and analytics dashboard

## Synthetic dataset

The dataset includes alarm metadata such as timestamp, alarm type, device, location, severity, duration, response time, frequency, and status. The model predicts the alarm severity category (Low, Medium, High, Critical) for operational decision support. Model inputs are restricted to alarm attributes available at prediction time; target-derived severity scores and whole-dataset severity rates are excluded from training. All generated example data is synthetic; predictions and visual insights should not be treated as operational findings until validated against representative real data.

## Supplied workbook model

`Data for Visualization` is the labelled source for the external model. It has
85,397 events, a timestamp, tag name, alarm group, alarm type and four numeric
severity codes. Training uses a chronological 80/20 split so evaluation is on
future events, and it excludes severity and any target-derived score from the
features. The source does not define whether a higher numeric severity code is
more urgent, so the model preserves labels as `Level_1` through `Level_4`
rather than guessing Low/Medium/High/Critical. The workbook's `P(Y=1)` field is
a precomputed logistic-model output, not an observed outcome, and is not used
as a training label.

The level distribution is heavily imbalanced: Level 4 appears only 63 times in
the whole source. The evaluation summary reports per-level precision and recall
alongside overall accuracy, and the supplied-workbook dashboard keeps this
warning visible. It is decision support only until severity definitions and
more rare-class labels are available.

## Original synthetic demo performance

- **Overall accuracy**: 82.4%
- **Macro F1-score**: 81.3%
- **Critical alarm precision**: 90.3% | **Critical recall**: 63.7%
- **Low alarm recall**: 95.3%

## Business use case

The goal is to reduce alarm overload, prioritize critical alarms, and improve response efficiency through machine-learning-driven alarm intelligence. Key challenges addressed:

- **Alarm fatigue**: Operators become desensitized when thousands of alarms fire daily
- **Severity triage**: ML-based classification helps prioritize critical events automatically
- **Temporal patterns**: Hour × day-of-week heatmaps reveal peak risk windows for staffing
- **Decision support**: Real-time severity prediction with confidence scores aids operator judgment

## Technology stack

- Python · Pandas · NumPy · Scikit-learn · Plotly · Streamlit · Matplotlib · Seaborn · Joblib
