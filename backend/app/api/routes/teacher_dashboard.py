
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, case

from app.core.database import get_db
from app.middleware.auth import require_role
from app.models.user import User, UserRole
from app.models.exam import Exam
from app.models.answer_sheet import AnswerSheet
from app.models.evaluation import Evaluation

router = APIRouter(
    prefix="/api/teacher/dashboard",
    tags=["Teacher Dashboard"]
)


def get_teacher_answer_sheets(db: Session, teacher_id: int):
    return (
        db.query(AnswerSheet)
        .join(Exam, AnswerSheet.exam_id == Exam.id)
        .filter(Exam.assigned_teacher == teacher_id)
    )


# 1. Teacher profile
@router.get("/profile")
def get_teacher_profile(
    current_user: User = Depends(require_role(UserRole.TEACHER))
):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role.value
    }


# 2. Dashboard statistics
@router.get("/stats")
def get_teacher_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.TEACHER))
):
    answer_sheets_query = get_teacher_answer_sheets(
        db, current_user.id
    )

    total_answer_sheets = answer_sheets_query.count()

    completed = answer_sheets_query.filter(
        AnswerSheet.evaluation_status == "COMPLETED"
    ).count()

    pending_review = answer_sheets_query.filter(
        AnswerSheet.evaluation_status != "COMPLETED"
    ).count()

    in_review = answer_sheets_query.filter(
        AnswerSheet.ocr_status == "COMPLETED",
        AnswerSheet.evaluation_status != "COMPLETED"
    ).count()

    pending = answer_sheets_query.filter(
        AnswerSheet.ocr_status != "COMPLETED",
        AnswerSheet.evaluation_status != "COMPLETED"
    ).count()

    total_evaluations = (
        db.query(func.count(func.distinct(Evaluation.answer_sheet_id)))
        .join(
            AnswerSheet,
            Evaluation.answer_sheet_id == AnswerSheet.id
        )
        .join(Exam, AnswerSheet.exam_id == Exam.id)
        .filter(Exam.assigned_teacher == current_user.id)
        .scalar()
    ) or 0

    return {
        "total_evaluations": total_evaluations,
        "total_answer_sheets": total_answer_sheets,
        "completed": completed,
        "pending_review": pending_review,
        "in_review": in_review,
        "pending": pending
    }


# 3. Recent evaluation activity, grouped by exam
@router.get("/recent-evaluations")
def get_recent_teacher_evaluations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.TEACHER))
):
    results = (
        db.query(
            Exam.id.label("exam_id"),
            Exam.title.label("exam"),
            Exam.subject.label("subject"),
            func.count(AnswerSheet.id).label("total_sheets"),
            func.max(AnswerSheet.created_at).label("last_activity"),
            func.sum(
                case(
                    (AnswerSheet.evaluation_status == "COMPLETED", 1),
                    else_=0
                )
            ).label("completed_sheets"),
            func.sum(
                case(
                    (AnswerSheet.ocr_status == "COMPLETED", 1),
                    else_=0
                )
            ).label("ocr_completed_sheets")
        )
        .join(AnswerSheet, AnswerSheet.exam_id == Exam.id)
        .filter(Exam.assigned_teacher == current_user.id)
        .group_by(Exam.id, Exam.title, Exam.subject)
        .order_by(func.max(AnswerSheet.created_at).desc())
        .limit(5)
        .all()
    )

    recent_evaluations = []

    for item in results:
        if item.completed_sheets == item.total_sheets:
            status_text = "Completed"
        elif item.ocr_completed_sheets > 0:
            status_text = "In Review"
        else:
            status_text = "Pending"

        recent_evaluations.append({
            "exam_id": item.exam_id,
            "subject": item.subject,
            "exam": item.exam,
            "students": item.total_sheets,
            "date": (
                item.last_activity.strftime("%d %b %Y")
                if item.last_activity else None
            ),
            "status": status_text
        })

    return recent_evaluations


# 4. Answer sheets assigned to the logged-in teacher
@router.get("/answer-sheets")
def get_teacher_answer_sheets(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.TEACHER))
):
    results = (
        db.query(
            AnswerSheet.id,
            AnswerSheet.file_name,
            AnswerSheet.ocr_status,
            AnswerSheet.evaluation_status,
            AnswerSheet.created_at,
            Exam.id.label("exam_id"),
            Exam.title.label("exam_title"),
            Exam.subject,
            User.name.label("student_name")
        )
        .join(Exam, AnswerSheet.exam_id == Exam.id)
        .join(User, AnswerSheet.student_id == User.id)
        .filter(Exam.assigned_teacher == current_user.id)
        .order_by(AnswerSheet.created_at.desc())
        .all()
    )

    return [
        {
            "id": item.id,
            "file_name": item.file_name,
            "student_name": item.student_name,
            "exam_id": item.exam_id,
            "exam_title": item.exam_title,
            "subject": item.subject,
            "ocr_status": item.ocr_status,
            "evaluation_status": item.evaluation_status,
            "created_at": (
                item.created_at.isoformat()
                if item.created_at else None
            )
        }
        for item in results
    ]

@router.get("/recent-evaluations")
def get_recent_teacher_evaluations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.TEACHER))
):
    results = (
        db.query(
            Exam.id.label("exam_id"),
            Exam.title.label("exam"),
            Exam.subject.label("subject"),
            func.count(
                func.distinct(AnswerSheet.student_id)
            ).label("total_students"),
            func.count(AnswerSheet.id).label("total_sheets"),
            func.max(AnswerSheet.created_at).label("last_activity"),
            func.sum(
                case(
                    (AnswerSheet.evaluation_status == "COMPLETED", 1),
                    else_=0
                )
            ).label("completed_sheets"),
            func.sum(
                case(
                    (AnswerSheet.ocr_status == "COMPLETED", 1),
                    else_=0
                )
            ).label("ocr_completed_sheets")
        )
        .join(AnswerSheet, AnswerSheet.exam_id == Exam.id)
        .filter(Exam.assigned_teacher == current_user.id)
        .group_by(Exam.id, Exam.title, Exam.subject)
        .order_by(func.max(AnswerSheet.created_at).desc())
        .all()
    )

    evaluations = []

    for item in results:
        if item.completed_sheets == item.total_sheets:
            status_text = "Completed"
        elif item.ocr_completed_sheets > 0:
            status_text = "In Review"
        else:
            status_text = "Pending"

        evaluations.append({
            "exam_id": item.exam_id,
            "title": item.exam,
            "subject": item.subject,
            "students": item.total_students,
            "status": status_text,
            "date": (
                item.last_activity.strftime("%d %b %Y")
                if item.last_activity else None
            )
        })

    return evaluations
