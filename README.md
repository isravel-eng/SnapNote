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

### Thanzil Hussain A — Geometry and rectification
Python developer

- Image loading and validation
- RGB / HSV or HSI conversion
- Board detection and corner detection
- Perspective transformation
- Rectified image output
---
  
### Sekar M — Enhancement and cleanup
  Python developer
- Histogram processing and contrast enhancement
- Noise reduction and spatial/frequency filters
- Sharpening and color enhancement
- Thresholding, edge detection and morphology
- Enhanced image output
---
  
### Chidroop MJ — Integration and backend
  Backend developer
- Collect and integrate both developers' Python modules
- Create the complete processing pipeline
- Build FastAPI endpoints
- Validate requests and return images and metrics
- Test and deploy the backend
---
  
### Isravel Y — Android and API integration
  Android developer
- Java + XML Android app
- CameraX and Android Photo Picker
- Retrofit/OkHttp API communication
- Display original and processed images
- Save, share, export and maintain local history
- Coordinate the API contract with Friend 3
