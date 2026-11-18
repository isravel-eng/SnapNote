# SnapNote
```
SnapNote/
│
├── android/                         # Your Java Android application
│   ├── app/
│   ├── gradle/
│   └── README.md
│
├── backend/                         # Python backend
│   ├── app/
│   │   ├── main.py                  # FastAPI entry point
│   │   ├── config.py                # Backend configuration
│   │   │
│   │   ├── api/
│   │   │   └── routes/
│   │   │       ├── health.py
│   │   │       ├── processing.py
│   │   │       └── results.py
│   │   │
│   │   ├── processing/
│   │   │   ├── image_io.py
│   │   │   ├── geometry.py
│   │   │   ├── enhancement.py
│   │   │   ├── segmentation.py
│   │   │   └── compression.py
│   │   │
│   │   ├── services/
│   │   │   └── pipeline.py
│   │   │
│   │   └── schemas/
│   │       └── response.py
│   │
│   ├── notebooks/                   # Jupyter experiments
│   │   ├── geometry/
│   │   ├── enhancement/
│   │   └── segmentation/
│   │
│   ├── tests/
│   │   ├── test_geometry.py
│   │   ├── test_enhancement.py
│   │   └── test_api.py
│   │
│   ├── results/                     # Temporary processed images
│   ├── requirements.txt
│   └── .env.example
│
├── docs/
│   ├── API_CONTRACT.md
│   ├── TEAM_TASKS.md
│   └── NOTEBOOK_TO_PYTHON.md
│
├── .gitignore
└── README.md

```
