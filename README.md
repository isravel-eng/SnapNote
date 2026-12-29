# SnapNote
```
SnapNote/
│
├── android/                         # Your Java Android application
│   ├── app/
│   ├── gradle/
│   └── README.md
│
├── backend/                         # Python FastAPI backend (see backend/README.md)
│   ├── app/
│   │   ├── main.py                  # FastAPI entry point
│   │   ├── api/v1/endpoints/        # health.py, processing.py
│   │   ├── core/                    # config.py, constants.py, exceptions.py, logging.py
│   │   ├── pipeline/                # config.py, orchestrator.py, result.py, timeline.py
│   │   ├── processing/              # geometry/, enhancement/, segmentation/, compression/, io/
│   │   ├── schemas/                 # processing.py, responses.py
│   │   ├── services/                # processing_service.py
│   │   ├── storage/                 # local_storage.py
│   │   └── utils/                   # validators.py
│   ├── storage/                     # originals/, processed/, metadata/
│   ├── tests/
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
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
