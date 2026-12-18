from fastapi import FastAPI

from app.api import materials, projects

app = FastAPI(title="Millwork Estimating", version="0.1.0")
app.include_router(materials.router)
app.include_router(projects.router)


@app.get("/health")
def health():
    return {"status": "ok"}
