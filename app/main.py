from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
import time
import os

from .extractor import extract_text_from_file
from .image_extractor import extract_images_from_pdf, extract_images_from_image_file
from .parser import parse_question_paper

app = FastAPI(
    title="Question Paper OCR API",
    description="Extract structured CIE question paper data using EasyOCR",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.get("/", response_class=HTMLResponse)
async def root():
    return HTMLResponse(content="""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Question Paper OCR API</title>
        <style>
            body { font-family: system-ui, sans-serif; max-width: 800px; margin: 50px auto; padding: 20px; background: #f0f4f8; }
            .container { background: white; padding: 40px; border-radius: 16px; box-shadow: 0 4px 24px rgba(0,0,0,0.08); }
            h1 { color: #1a202c; } .status { color: #38a169; font-weight: bold; font-size: 1.1em; }
            .endpoint { background: #f7fafc; padding: 12px 16px; border-radius: 8px; border-left: 4px solid #4f46e5; font-family: monospace; margin: 10px 0; }
            a { color: #4f46e5; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>📄 Question Paper OCR API</h1>
            <p class="status">✅ Status: ONLINE</p>
            <h2>Endpoints</h2>
            <div class="endpoint">POST /extract — Upload PDF / Image / DOCX → structured JSON</div>
            <div class="endpoint">GET /health — Health check</div>
            <p><a href="/docs">Interactive Docs (Swagger)</a> · <a href="/redoc">ReDoc</a></p>
        </div>
    </body>
    </html>
    """)


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "ocr_engine": "EasyOCR",
        "supported_formats": ["pdf", "png", "jpg", "jpeg", "webp", "docx"],
        "version": "1.0.0"
    }


@app.post("/extract")
async def extract_question_paper(file: UploadFile = File(...)):
    start_time = time.time()

    filename = file.filename or ""
    ext      = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    supported = {"pdf", "png", "jpg", "jpeg", "webp", "docx"}
    if ext not in supported:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: {', '.join(supported)}"
        )

    file_bytes = await file.read()
    if len(file_bytes) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Max size is 20MB.")

    try:
        extracted_text, pages_processed = extract_text_from_file(file_bytes, ext)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Text extraction failed: {str(e)}")

    if not extracted_text or len(extracted_text.strip()) < 20:
        raise HTTPException(status_code=422, detail="Could not extract readable text from file.")

    try:
        parsed = parse_question_paper(extracted_text)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Parsing failed: {str(e)}")

    # Extract embedded images
    images = []
    try:
        if ext == "pdf":
            images = extract_images_from_pdf(file_bytes)
        elif ext in {"png", "jpg", "jpeg", "webp"}:
            images = extract_images_from_image_file(file_bytes, ext)
    except Exception as e:
        print(f"Image extraction warning: {e}")

    processing_time = round(time.time() - start_time, 3)

    return JSONResponse(content={
        "status":                  "success",
        "filename":                filename,
        "pages_processed":         pages_processed,
        "processing_time_seconds": processing_time,
        "raw_text_preview":        extracted_text[:500] + "..." if len(extracted_text) > 500 else extracted_text,
        "question_parts":          parsed["question_parts"],
        "total_marks":             parsed["total_marks"],
        "warnings":                parsed.get("warnings", []),
        "images": {
            "count":  len(images),
            "items":  images,
        },
    })


@app.post("/debug")
async def debug_extract(file: UploadFile = File(...)):
    file_bytes = await file.read()
    filename   = file.filename or ""
    ext        = filename.rsplit(".", 1)[-1].lower()
    text, pages = extract_text_from_file(file_bytes, ext)
    return JSONResponse(content={
        "pages_processed": pages,
        "full_text":       text,
        "lines":           text.splitlines()
    })


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(status_code=404, content={
        "status":              "error",
        "message":             "Endpoint not found",
        "available_endpoints": ["/", "/health", "/extract", "/docs"]
    })


@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    return JSONResponse(status_code=500, content={
        "status":  "error",
        "message": "Internal server error"
    })


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 7860))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=False)