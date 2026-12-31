import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.teacher_dashboard import router as teacher_dashboard_router
from app.core.database import Base, engine
from app.api.routes.users import router as users_router
from fastapi.middleware.cors import CORSMiddleware
from app.models.exam import Exam
from app.models.answer_sheet import AnswerSheet
from app.api.routes.exams import router as exams_router
from app.api.routes.answer_sheet import router as answer_sheet_router
from app.models.evaluation import Evaluation
from fastapi.middleware.cors import CORSMiddleware
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(ENV_FILE)
Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="EvalAI API",
    description="AI-powered theory exam evaluation system",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
) 

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


app.include_router(auth_router)
app.include_router(users_router)
app.include_router(exams_router)
app.include_router(teacher_dashboard_router)
app.include_router(answer_sheet_router)
@app.get("/")
def root():
    return {
        "message": "EvalAI Backend is running"
    }