from fastapi import FastAPI

from app.api import documents, estimates, materials, projects

app = FastAPI(title="Millwork Estimating", version="0.2.0")
app.include_router(materials.router)
app.include_router(projects.router)
app.include_router(documents.router)
app.include_router(estimates.router)


@app.get("/health")
def health():
    return {"status": "ok"}
